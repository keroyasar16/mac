<#
.SYNOPSIS
    Goalcheck Windows Server 2022 Deployment Script
.DESCRIPTION
    Deploys Goalcheck Flask application on Windows Server 2022 with IIS as reverse proxy
.NOTES
    Run as Administrator in PowerShell
    Requires: Windows Server 2022, .NET 6+ (for IIS), Python 3.11+
#>

param(
    [string]$Domain = "goalcheck.org",
    [string]$Email = "admin@goalcheck.org",
    [string]$RepoUrl = "https://github.com/keroyasar16/mac.git",
    [string]$Branch = "main",
    [string]$InstallPath = "C:\goalcheck",
    [string]$PythonVersion = "3.12"
)

$ErrorActionPreference = "Stop"

# Import IIS PowerShell module early
Import-Module WebAdministration -ErrorAction SilentlyContinue

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $color = switch ($Level) {
        "INFO" { "Green" }
        "WARN" { "Yellow" }
        "ERROR" { "Red" }
        default { "White" }
    }
    Write-Host "[$timestamp] [$Level] $Message" -ForegroundColor $color
}

function Check-Admin {
    $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Write-Log "This script must be run as Administrator!" "ERROR"
        exit 1
    }
}

function Install-Chocolatey {
    if (-not (Get-Command choco -ErrorAction SilentlyContinue)) {
        Write-Log "Installing Chocolatey..."
        Set-ExecutionPolicy Bypass -Scope Process -Force
        [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor 3072
        Invoke-Expression ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
    }
}

function Install-Dependencies {
    Write-Log "Installing dependencies via Chocolatey..."
    choco install -y python --version=$PythonVersion
    choco install -y git
    choco install -y nssm
    choco install -y win-acme

    # Refresh environment
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
}

function Install-IIS {
    Write-Log "Installing IIS with required modules..."
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-WebServerRole -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-WebServer -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-CommonHttpFeatures -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-HttpErrors -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-HttpRedirect -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-ApplicationDevelopment -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-NetFxExtensibility45 -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-HealthAndDiagnostics -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-HttpLogging -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-RequestMonitor -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-Security -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-RequestFiltering -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-Performance -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-WebServerManagementTools -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-ManagementConsole -All
    Enable-WindowsOptionalFeature -Online -FeatureName NetFx4Extended-ASPNET45 -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-ApplicationInit -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-WebSockets -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-HttpCompressionDynamic -All
    Enable-WindowsOptionalFeature -Online -FeatureName IIS-HttpCompressionStatic -All

    # Install URL Rewrite Module (NOT a Windows feature - separate MSI)
    if (-not (Test-Path "C:\Program Files\IIS\UrlRewrite")) {
        Write-Log "Installing URL Rewrite Module via MSI..."
        $urls = @(
            "https://www.iis.net/media/download/rewrite/rewrite_amd64_en-US.msi",
            "https://download.microsoft.com/download/C/9/E/C9E8180D-4E51-40A6-9BF8-78A92FE3FCC3/rewrite_amd64_en-US.msi",
            "https://go.microsoft.com/fwlink/?LinkId=118905"
        )
        $installed = $false
        foreach ($urlRewriteUrl in $urls) {
            try {
                $installerPath = "$env:TEMP\rewrite.msi"
                Invoke-WebRequest -Uri $urlRewriteUrl -OutFile $installerPath -UseBasicParsing -ErrorAction Stop
                Start-Process msiexec.exe -ArgumentList "/i", $installerPath, "/quiet", "/norestart" -Wait -ErrorAction Stop
                Remove-Item $installerPath -Force -ErrorAction SilentlyContinue
                $installed = $true
                Write-Log "URL Rewrite Module installed successfully from $urlRewriteUrl"
                break
            } catch {
                $errMsg = $_.Exception.Message
                Write-Log "Failed to download from ${urlRewriteUrl}: $errMsg" "WARN"
            }
        }
        if (-not $installed) {
            Write-Log "All URL Rewrite MSI downloads failed. Please install manually from https://www.iis.net/downloads/microsoft/url-rewrite" "ERROR"
        }
    } else {
        Write-Log "URL Rewrite Module already installed."
    }

    # Install IIS Management Tools (for WebAdministration module)
    Write-Log "Installing IIS Management Tools..."
    Install-WindowsFeature -Name Web-Mgmt-Tools, Web-Scripting-Tools, Web-Mgmt-Console -ErrorAction SilentlyContinue
}

function Setup-Application {
    Write-Log "Setting up application at $InstallPath..."

    # Create directory
    if (-not (Test-Path $InstallPath)) {
        New-Item -ItemType Directory -Path $InstallPath -Force | Out-Null
    }

    # Clone or update repository
    if (Test-Path "$InstallPath\.git") {
        Write-Log "Repository exists, pulling latest changes..."
        Set-Location $InstallPath
        git fetch origin
        git reset --hard "origin/$Branch"
    } else {
        Write-Log "Cloning repository..."
        git clone -b $Branch $RepoUrl $InstallPath
    }

    Set-Location $InstallPath

    # Create virtual environment
    if (-not (Test-Path "$InstallPath\venv")) {
        Write-Log "Creating Python virtual environment..."
        python -m venv venv
    }

    # Install dependencies
    Write-Log "Installing Python dependencies..."
    & "$InstallPath\venv\Scripts\pip.exe" install --upgrade pip
    & "$InstallPath\venv\Scripts\pip.exe" install -r requirements.txt

    # Create .env from example if not exists
    if (-not (Test-Path "$InstallPath\.env")) {
        Write-Log "Creating .env from example..."
        Copy-Item "$InstallPath\.env.example" "$InstallPath\.env"
        Write-Log "IMPORTANT: Edit $InstallPath\.env with your legal information!" "WARN"
    }

    # Create logs and data directories
    New-Item -ItemType Directory -Path "$InstallPath\logs" -Force | Out-Null
    New-Item -ItemType Directory -Path "$InstallPath\data" -Force | Out-Null
}

function Create-WebConfig {
    Write-Log "Creating web.config for IIS reverse proxy..."
    $webConfig = @"
<?xml version="1.0" encoding="UTF-8"?>
<configuration>
  <system.webServer>
    <rewrite>
      <rules>
        <rule name="HealthCheck" stopProcessing="true">
          <match url="^healthz$" />
          <action type="Rewrite" url="http://localhost:8000/healthz" />
          <serverVariables>
            <set name="HTTP_X_FORWARDED_PROTO" value="{CACHE_URL_SCHEME}" />
            <set name="HTTP_X_FORWARDED_FOR" value="{REMOTE_ADDR}" />
            <set name="HTTP_X_ORIGINAL_HOST" value="{HTTP_HOST}" />
          </serverVariables>
        </rule>
        <rule name="StaticFiles" stopProcessing="true">
          <match url="^static/(.*)" />
          <conditions>
            <add input="{REQUEST_FILENAME}" matchType="IsFile" />
          </conditions>
          <action type="None" />
        </rule>
        <rule name="Favicon" stopProcessing="true">
          <match url="^favicon\.ico$" />
          <conditions>
            <add input="{REQUEST_FILENAME}" matchType="IsFile" />
          </conditions>
          <action type="None" />
        </rule>
        <rule name="BrandAssets" stopProcessing="true">
          <match url="^brand/(.*)" />
          <conditions>
            <add input="{REQUEST_FILENAME}" matchType="IsFile" />
          </conditions>
          <action type="None" />
        </rule>
        <rule name="ProxyToFlask" stopProcessing="true">
          <match url="(.*)" />
          <action type="Rewrite" url="http://localhost:8000/{R:1}" />
          <serverVariables>
            <set name="HTTP_X_ORIGINAL_HOST" value="{HTTP_HOST}" />
            <set name="HTTP_X_FORWARDED_PROTO" value="https" />
            <set name="HTTP_X_FORWARDED_FOR" value="{REMOTE_ADDR}" />
            <set name="HTTP_X_REAL_IP" value="{REMOTE_ADDR}" />
          </serverVariables>
        </rule>
      </rules>
      <outboundRules>
        <rule name="FixAbsoluteLinks" preCondition="IsHtml">
          <match filterByTags="A, Area, Base, Form, Frame, Head, IFrame, Img, Input, Link, Script" pattern="^http://localhost:8000/(.*)" />
          <action type="Rewrite" value="https://{HTTP_X_ORIGINAL_HOST}/{R:1}" />
        </rule>
        <rule name="FixRootLinks" preCondition="IsHtml">
          <match filterByTags="A, Area, Base, Form, Frame, Head, IFrame, Img, Input, Link, Script" pattern="^http://localhost:8000$" />
          <action type="Rewrite" value="https://{HTTP_X_ORIGINAL_HOST}/" />
        </rule>
        <preConditions>
          <preCondition name="IsHtml">
            <add input="{RESPONSE_CONTENT_TYPE}" pattern="^text/html" />
          </preCondition>
        </preConditions>
      </outboundRules>
    </rewrite>
    <httpProtocol>
      <customHeaders>
        <add name="X-Frame-Options" value="SAMEORIGIN" />
        <add name="X-Content-Type-Options" value="nosniff" />
        <add name="X-XSS-Protection" value="1; mode=block" />
        <add name="Referrer-Policy" value="strict-origin-when-cross-origin" />
        <add name="Permissions-Policy" value="geolocation=(), microphone=(), camera=()" />
      </customHeaders>
    </httpProtocol>
    <security>
      <requestFiltering>
        <requestLimits maxAllowedContentLength="10485760" />
        <hiddenSegments>
          <add segment="venv" />
          <add segment=".git" />
          <add segment="__pycache__" />
          <add segment=".env" />
        </hiddenSegments>
      </requestFiltering>
    </security>
    <httpCompression directory="%SystemDrive%\inetpub\temp\IIS Temporary Compressed Files">
      <scheme name="gzip" dll="%Windir%\system32\inetsrv\gzip.dll" staticCompressionLevel="9" />
      <dynamicTypes>
        <add mimeType="text/*" enabled="true" />
        <add mimeType="message/*" enabled="true" />
        <add mimeType="application/json" enabled="true" />
        <add mimeType="application/javascript" enabled="true" />
        <add mimeType="application/xml" enabled="true" />
        <add mimeType="application/atom+xml" enabled="true" />
        <add mimeType="application/x-javascript" enabled="true" />
        <add mimeType="application/xml+rss" enabled="true" />
        <add mimeType="image/svg+xml" enabled="true" />
      </dynamicTypes>
      <staticTypes>
        <add mimeType="text/*" enabled="true" />
        <add mimeType="message/*" enabled="true" />
        <add mimeType="application/json" enabled="true" />
        <add mimeType="application/javascript" enabled="true" />
        <add mimeType="application/xml" enabled="true" />
        <add mimeType="application/atom+xml" enabled="true" />
        <add mimeType="application/x-javascript" enabled="true" />
        <add mimeType="application/xml+rss" enabled="true" />
        <add mimeType="image/svg+xml" enabled="true" />
      </staticTypes>
    </httpCompression>
    <urlCompression doStaticCompression="true" doDynamicCompression="true" />
    <staticContent>
      <clientCache cacheControlMode="UseMaxAge" cacheControlMaxAge="365.00:00:00" />
      <mimeMap fileExtension=".woff2" mimeType="font/woff2" />
      <mimeMap fileExtension=".woff" mimeType="font/woff" />
    </staticContent>
    <directoryBrowse enabled="false" />
  </system.webServer>
  <appSettings>
    <add key="PYTHONPATH" value="C:\goalcheck" />
    <add key="APP_HOST" value="0.0.0.0" />
    <add key="PORT" value="8000" />
  </appSettings>
</configuration>
"@
    $webConfig | Out-File -FilePath "$InstallPath\web.config" -Encoding UTF8
}

function Create-IISSite {
    Write-Log "Creating IIS site..."

    # Import IIS PowerShell module
    Import-Module WebAdministration -ErrorAction Stop

    # Stop default site
    Stop-WebSite -Name "Default Web Site" -ErrorAction SilentlyContinue

    # Create application pool
    $poolName = "GoalcheckAppPool"
    try {
        Get-WebAppPoolState -Name $poolName -ErrorAction Stop
        Remove-WebAppPool -Name $poolName -Confirm:$false -ErrorAction Stop
    } catch {
        # AppPool doesn't exist, continue
    }
    New-WebAppPool -Name $poolName
    Set-ItemProperty "IIS:\AppPools\$poolName" -Name "managedPipelineMode" -Value "Integrated"
    Set-ItemProperty "IIS:\AppPools\$poolName" -Name "managedRuntimeVersion" -Value ""
    # Use ApplicationPoolIdentity (built-in, no password needed, more secure)
    Set-ItemProperty "IIS:\AppPools\$poolName" -Name "processModel.identityType" -Value "ApplicationPoolIdentity"
    Set-ItemProperty "IIS:\AppPools\$poolName" -Name "startMode" -Value "AlwaysRunning"
    Set-ItemProperty "IIS:\AppPools\$poolName" -Name "processModel.idleTimeout" -Value "00:00:00"
    # Increase limits for Flask app
    Set-ItemProperty "IIS:\AppPools\$poolName" -Name "processModel.maxProcesses" -Value 1
    Set-ItemProperty "IIS:\AppPools\$poolName" -Name "cpu.limit" -Value 0
    Set-ItemProperty "IIS:\AppPools\$poolName" -Name "cpu.action" -Value "NoAction"

    # Create site
    $siteName = "Goalcheck"
    if (Get-Website -Name $siteName -ErrorAction SilentlyContinue) {
        Remove-Website -Name $siteName -Confirm:$false
    }
    New-Website -Name $siteName -Port 80 -PhysicalPath $InstallPath -ApplicationPool $poolName -HostHeader $Domain

    # Add www binding
    New-WebBinding -Name $siteName -IPAddress "*" -Port 80 -HostHeader "www.$Domain"

    Write-Log "IIS site created. SSL will be configured by win-acme."
}

function Create-NSSMService {
    Write-Log "Creating Windows service with NSSM..."
    $serviceName = "Goalcheck"
    $pythonExe = "$InstallPath\venv\Scripts\python.exe"
    $appScript = "$InstallPath\run_web.py"

    # Stop and remove existing service
    if (Get-Service -Name $serviceName -ErrorAction SilentlyContinue) {
        Stop-Service -Name $serviceName -Force -ErrorAction SilentlyContinue
        sc.exe delete $serviceName
        Start-Sleep 2
    }

    # Install service
    nssm install $serviceName $pythonExe $appScript
    nssm set $serviceName AppDirectory $InstallPath
    nssm set $serviceName AppEnvironmentExtra "APP_HOST=0.0.0.0;PORT=8000;PYTHONUNBUFFERED=1"
    nssm set $serviceName AppStdout "$InstallPath\logs\goalcheck-stdout.log"
    nssm set $serviceName AppStderr "$InstallPath\logs\goalcheck-stderr.log"
    nssm set $serviceName AppRotateFiles 1
    nssm set $serviceName AppRotateBytes 10485760
    nssm set $serviceName Start SERVICE_AUTO_START
    nssm set $serviceName Description "Goalcheck Flask Application"
    nssm set $serviceName DependOnService W3SVC

    # Set recovery actions
    nssm set $serviceName AppExit Default Restart
    nssm set $serviceName AppThrottle 1500
    nssm set $serviceName AppRestartDelay 10000

    Write-Log "Service installed. Starting..."
    Start-Service -Name $serviceName
    Start-Sleep 3

    if ((Get-Service -Name $serviceName).Status -eq 'Running') {
        Write-Log "Service started successfully!"
    } else {
        Write-Log "Service failed to start. Check logs at $InstallPath\logs\" "ERROR"
    }
}

function Setup-SSL {
    Write-Log "Setting up SSL with win-acme..."
    Write-Log "Run win-acme manually after this script completes:" "WARN"
    Write-Log "  wacs.exe --target iis --host $Domain --host www.$Domain --email $Email --accepttos --validation selfhosting --store pemfiles --installation iis" "WARN"
}

function Verify-Deployment {
    Write-Log "Verifying deployment..."
    Start-Sleep 5

    # Check service
    $service = Get-Service -Name "Goalcheck" -ErrorAction SilentlyContinue
    if ($service -and $service.Status -eq 'Running') {
        Write-Log "Goalcheck service: RUNNING"
    } else {
        Write-Log "Goalcheck service: NOT RUNNING" "ERROR"
    }

    # Check local health endpoint
    try {
        $response = Invoke-WebRequest -Uri "http://localhost:8000/healthz" -TimeoutSec 10 -UseBasicParsing
        if ($response.StatusCode -eq 200) {
            Write-Log "Local health check: PASSED"
        }
    } catch {
        Write-Log "Local health check: FAILED" "ERROR"
    }

    # Check IIS
    $site = Get-Website -Name "Goalcheck" -ErrorAction SilentlyContinue
    if ($site -and $site.State -eq 'Started') {
        Write-Log "IIS site: RUNNING"
    } else {
        Write-Log "IIS site: NOT RUNNING" "ERROR"
    }
}

function Main {
    Check-Admin
    Write-Log "Starting Goalcheck deployment on Windows Server 2022..."
    Write-Log "Domain: $Domain"
    Write-Log "Install Path: $InstallPath"

    Install-Chocolatey
    Install-Dependencies
    Install-IIS
    Setup-Application
    Create-WebConfig
    Create-IISSite
    Create-NSSMService
    Setup-SSL
    Verify-Deployment

    Write-Log "========================================"
    Write-Log "Deployment completed!"
    Write-Log "========================================"
    Write-Log "Next steps:"
    Write-Log "1. Edit $InstallPath\.env with your legal info" "WARN"
    Write-Log "2. Run win-acme for SSL: wacs.exe --target iis --host $Domain --host www.$Domain --email $Email --accepttos --validation selfhosting --store pemfiles --installation iis" "WARN"
    Write-Log "3. Restart service after .env changes: Restart-Service Goalcheck" "WARN"
    Write-Log "4. Check logs: Get-Content $InstallPath\logs\goalcheck-stderr.log -Wait"
    Write-Log ""
    Write-Log "Application should be available at:"
    Write-Log "  HTTP:  http://$Domain (redirects to HTTPS after SSL)"
    Write-Log "  HTTPS: https://$Domain (after win-acme)"
}

Main