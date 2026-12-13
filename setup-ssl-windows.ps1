<#
.SYNOPSIS
    Sets up SSL certificates for Goalcheck on Windows Server using win-acme (Let's Encrypt)
.DESCRIPTION
    Run as Administrator after IIS site is created
    Requires: win-acme (wacs.exe) installed
#>

param(
    [string]$Domain = "goalcheck.org",
    [string]$Email = "admin@goalcheck.org",
    [string]$SiteName = "Goalcheck"
)

$ErrorActionPreference = "Stop"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $color = switch ($Level) { "INFO" { "Green" } "WARN" { "Yellow" } "ERROR" { "Red" } default { "White" } }
    Write-Host "[$timestamp] [$Level] $Message" -ForegroundColor $color
}

# Check if win-acme is available
$wacsPath = "C:\Program Files\win-acme\wacs.exe"
if (-not (Test-Path $wacsPath)) {
    Write-Log "win-acme not found at $wacsPath" "WARN"
    Write-Log "Installing via Chocolatey..." "WARN"
    choco install -y win-acme
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
}

# Verify IIS site exists
$site = Get-Website -Name $SiteName -ErrorAction SilentlyContinue
if (-not $site) {
    Write-Log "IIS site '$SiteName' not found!" "ERROR"
    exit 1
}

Write-Log "Setting up SSL for $Domain (and www.$Domain) on IIS site '$SiteName'"

# Run win-acme
$arguments = @(
    "--target", "iis"
    "--host", $Domain
    "--host", "www.$Domain"
    "--email", $Email
    "--accepttos"
    "--validation", "selfhosting"
    "--store", "pemfiles"
    "--installation", "iis"
    "--sslsiteid", $site.Id.ToString()
)

Write-Log "Running: wacs.exe $($arguments -join ' ')"
& $wacsPath @arguments

if ($LASTEXITCODE -eq 0) {
    Write-Log "SSL certificate obtained and installed successfully!"
    Write-Log ""
    Write-Log "Certificate will auto-renew via win-acme scheduled task."
    Write-Log "Check scheduled tasks: 'win-acme renewal'"

    # Verify HTTPS binding
    $bindings = Get-WebBinding -Name $SiteName
    $httpsBinding = $bindings | Where-Object { $_.Protocol -eq "https" }
    if ($httpsBinding) {
        Write-Log "HTTPS binding found on port $($httpsBinding.BindingInformation.Split(':')[1])"
    } else {
        Write-Log "WARNING: No HTTPS binding found. Check IIS Manager." "WARN"
    }
} else {
    Write-Log "win-acme failed with exit code $LASTEXITCODE" "ERROR"
    Write-Log "Common issues:"
    Write-Log "  - Domain DNS not pointing to this server IP"
    Write-Log "  - Port 80 not accessible from internet (Let's Encrypt validation)"
    Write-Log "  - Firewall blocking port 80/443"
    exit 1
}