# pjadd.ps1 - Add project record to backend service manager
# Usage: pjadd [path] [name]
#   path - Project root directory (default: current directory)
#   name - Project name (default: directory name)

param(
    [Parameter(Position=0)]
    [string]$Path,

    [Parameter(Position=1)]
    [string]$Name
)

$ErrorActionPreference = 'Stop'

# Resolve project path
if (-not $Path) {
    $Path = (Get-Location).Path
} else {
    $Path = [System.IO.Path]::GetFullPath($Path)
}

if (-not (Test-Path $Path -PathType Container)) {
    Write-Host "[Error] Project directory does not exist: $Path"
    exit 1
}

# Resolve project name
if (-not $Name) {
    $Name = [System.IO.Path]::GetFileName($Path)
    if (-not $Name) { $Name = 'project' }
}

# Validate project structure
$frontendDir = Join-Path $Path 'frontend'
$backendDir = Join-Path $Path 'backend'

if (-not (Test-Path $frontendDir -PathType Container)) {
    Write-Host "[Warning] frontend/ directory not found in $Path"
}
if (-not (Test-Path $backendDir -PathType Container)) {
    Write-Host "[Warning] backend/ directory not found in $Path"
}

# Build request body
$body = @{
    name = $Name
    path = $Path
}

$jsonBytes = [System.Text.Encoding]::UTF8.GetBytes(($body | ConvertTo-Json -Compress))

Write-Host "Adding project..."
Write-Host "  Name: $Name"
Write-Host "  Path: $Path"
Write-Host ''

try {
    $response = Invoke-WebRequest `
        -Uri 'http://localhost:11021/api/projects' `
        -Method Post `
        -ContentType 'application/json; charset=utf-8' `
        -Body $jsonBytes `
        -UseBasicParsing
    Write-Host $response.Content
} catch {
    Write-Host "[Error] Request failed: $($_.Exception.Message)"
    Write-Host 'Please check if the backend is running (port 11021)'
    exit 1
}

Write-Host ''
Write-Host '[Done] Project added'
