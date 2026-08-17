# sscadd.ps1 - Add service record to backend service manager
# Usage: sscadd <command> [name] [category]

param(
    [Parameter(Mandatory=$true, Position=0)]
    [string]$Command,

    [Parameter(Position=1)]
    [string]$Name,

    [Parameter(Position=2)]
    [string]$Category
)

$ErrorActionPreference = 'Stop'

# Resolve service name
if (-not $Name) {
    $Name = [System.IO.Path]::GetFileNameWithoutExtension($Command.Split(' ')[0])
    if (-not $Name) { $Name = 'service' }
}

$workingDir = (Get-Location).Path
$port = $null

# Detect uvicorn and extract port
if ($Command -match 'uvicorn') {
    Write-Host '[Auto] uvicorn detected'
    if ($Command -match '--port\s+(\d+)') {
        $port = [int]$Matches[1]
    } else {
        $port = 8000
    }
    Write-Host "[Auto] Port: $port"
}

# Build request body
$body = @{
    name        = $Name
    command     = $Command
    working_dir = $workingDir
}
if ($port) { $body['port'] = $port }
if ($Category) { $body['categories'] = @($Category) }

$jsonBytes = [System.Text.Encoding]::UTF8.GetBytes(($body | ConvertTo-Json -Compress))

Write-Host "Adding service..."
Write-Host "  Name:    $Name"
Write-Host "  Command: $Command"
Write-Host "  WorkDir: $workingDir"
if ($port) { Write-Host "  Port:    $port" }
if ($Category) { Write-Host "  Category: $Category" }
Write-Host ''

try {
    $response = Invoke-WebRequest `
        -Uri 'http://localhost:11021/api/services' `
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
Write-Host '[Done] Service added'
