<#
.SYNOPSIS
    Creates Windows Service for Goalcheck using NSSM (Non-Sucking Service Manager)
.DESCRIPTION
    Run this AFTER deploy-windows.ps1 if you need to recreate/update the service
    Run as Administrator
#>

param(
    [string]$InstallPath = "C:\goalcheck",
    [string]$ServiceName = "Goalcheck"
)

$ErrorActionPreference = "Stop"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $color = switch ($Level) { "INFO" { "Green" } "WARN" { "Yellow" } "ERROR" { "Red" } default { "White" } }
    Write-Host "[$timestamp] [$Level] $Message" -ForegroundColor $color
}

# Check if NSSM is available
if (-not (Get-Command nssm -ErrorAction SilentlyContinue)) {
    Write-Log "NSSM not found. Installing via Chocolatey..." "WARN"
    choco install -y nssm
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
}

$pythonExe = "$InstallPath\venv\Scripts\python.exe"
$appScript = "$InstallPath\run_web.py"

if (-not (Test-Path $pythonExe)) {
    Write-Log "Python not found at $pythonExe. Run deploy-windows.ps1 first." "ERROR"
    exit 1
}

if (-not (Test-Path $appScript)) {
    Write-Log "Application script not found at $appScript." "ERROR"
    exit 1
}

Write-Log "Creating/Updating Windows service: $ServiceName"

# Stop and remove existing service
if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
    Write-Log "Stopping existing service..."
    Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
    Start-Sleep 2
    sc.exe delete $ServiceName
    Start-Sleep 2
}

# Install service
Write-Log "Installing service with NSSM..."
nssm install $ServiceName "$pythonExe" "$appScript"
nssm set $ServiceName AppDirectory "$InstallPath"
nssm set $ServiceName AppEnvironmentExtra "APP_HOST=0.0.0.0;PORT=8000;PYTHONUNBUFFERED=1"
nssm set $ServiceName AppStdout "$InstallPath\logs\goalcheck-stdout.log"
nssm set $ServiceName AppStderr "$InstallPath\logs\goalcheck-stderr.log"
nssm set $ServiceName AppRotateFiles 1
nssm set $ServiceName AppRotateBytes 10485760
nssm set $ServiceName Start SERVICE_AUTO_START
nssm set $ServiceName Description "Goalcheck Flask Application - Sports match results and fixtures"
nssm set $ServiceName DependOnService W3SVC

# Recovery settings
nssm set $ServiceName AppExit Default Restart
nssm set $ServiceName AppThrottle 1500
nssm set $ServiceName AppRestartDelay 10000

# Start service
Write-Log "Starting service..."
Start-Service -Name $ServiceName
Start-Sleep 3

$service = Get-Service -Name $ServiceName
if ($service.Status -eq 'Running') {
    Write-Log "Service started successfully!" "INFO"
    Write-Log "Status: $($service.Status)"
    Write-Log "StartType: $($service.StartType)"
} else {
    Write-Log "Service failed to start. Status: $($service.Status)" "ERROR"
    Write-Log "Check logs at: $InstallPath\logs\goalcheck-stderr.log" "ERROR"
    exit 1
}

Write-Log ""
Write-Log "Useful commands:"
Write-Log "  Restart service:  Restart-Service $ServiceName"
Write-Log "  Stop service:     Stop-Service $ServiceName"
Write-Log "  View logs:        Get-Content $InstallPath\logs\goalcheck-stderr.log -Wait"
Write-Log "  Service status:   Get-Service $ServiceName"