[CmdletBinding()]
param(
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'

# Some Windows sessions expose both Path and PATH. Normalize it before
# starting child processes, because Start-Process rejects duplicate keys.
$processEnvironment = [Environment]::GetEnvironmentVariables()
if ($processEnvironment.ContainsKey('Path') -and $processEnvironment.ContainsKey('PATH')) {
    $pathValue = [string]$processEnvironment['Path']
    [Environment]::SetEnvironmentVariable('PATH', $null, 'Process')
    [Environment]::SetEnvironmentVariable('Path', $pathValue, 'Process')
}
$projectRoot = Split-Path -Parent $PSCommandPath
$backendRoot = Join-Path $projectRoot 'backend'
$frontendRoot = Join-Path $projectRoot 'frontend'
$python = Join-Path $backendRoot '.venv\Scripts\python.exe'
$npm = 'C:\Program Files\nodejs\npm.cmd'
$runtimeRoot = Join-Path $projectRoot 'data\runtime'

function Get-FreePort([int]$firstPort) {
    for ($port = $firstPort; $port -lt ($firstPort + 100); $port++) {
        $listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
        if (-not $listener) {
            return $port
        }
    }
    throw "No available port was found from $firstPort to $($firstPort + 99)."
}

function Wait-ForHttp([string]$url, [int]$timeoutSeconds) {
    $deadline = (Get-Date).AddSeconds($timeoutSeconds)
    do {
        try {
            $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 300) {
                return
            }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    } while ((Get-Date) -lt $deadline)
    throw "Timed out waiting for $url."
}

if (-not (Test-Path -LiteralPath $python)) {
    throw "Python virtual environment is missing: $python"
}
if (-not (Test-Path -LiteralPath $npm)) {
    throw "npm.cmd was not found at $npm"
}
if (-not (Test-Path -LiteralPath (Join-Path $frontendRoot 'node_modules\.bin\next.cmd'))) {
    throw "Frontend dependencies are missing. Run npm.cmd install in the frontend directory once."
}

New-Item -ItemType Directory -Force -Path $runtimeRoot | Out-Null
$backendPort = Get-FreePort 8001
$frontendPort = Get-FreePort 3001
$backendUrl = "http://127.0.0.1:$backendPort"
$frontendUrl = "http://127.0.0.1:$frontendPort"
$env:CORS_ORIGINS = "$frontendUrl,http://localhost:$frontendPort,http://127.0.0.1:3000,http://localhost:3000"
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backendOut = Join-Path $runtimeRoot "backend-$stamp.out.log"
$backendErr = Join-Path $runtimeRoot "backend-$stamp.err.log"
$frontendOut = Join-Path $runtimeRoot "frontend-$stamp.out.log"
$frontendErr = Join-Path $runtimeRoot "frontend-$stamp.err.log"

$backend = Start-Process -FilePath $python `
    -ArgumentList @('-m', 'uvicorn', 'app.app_server:app', '--host', '127.0.0.1', '--port', "$backendPort") `
    -WorkingDirectory $backendRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $backendOut `
    -RedirectStandardError $backendErr `
    -PassThru

try {
    Wait-ForHttp "$backendUrl/api/health" 45

    $env:FILMAGENT_API_ORIGIN = $backendUrl
    $env:NEXT_PUBLIC_FILMAGENT_API_ORIGIN = $backendUrl
    $frontend = Start-Process -FilePath $npm `
        -ArgumentList @('run', 'dev', '--', '--hostname', '127.0.0.1', '--port', "$frontendPort") `
        -WorkingDirectory $frontendRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput $frontendOut `
        -RedirectStandardError $frontendErr `
        -PassThru

    Wait-ForHttp $frontendUrl 75
    Wait-ForHttp "$frontendUrl/api/health" 30

    @{
        started_at = (Get-Date).ToString('o')
        frontend_url = $frontendUrl
        backend_url = $backendUrl
        backend_process_id = $backend.Id
        frontend_process_id = $frontend.Id
        backend_stdout = $backendOut
        backend_stderr = $backendErr
        frontend_stdout = $frontendOut
        frontend_stderr = $frontendErr
    } | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $runtimeRoot 'last-start.json')

    Write-Host "FilmAgent is ready: $frontendUrl"
    Write-Host "Backend health: $backendUrl/api/health"
    if (-not $NoBrowser) {
        Start-Process $frontendUrl
    }
} catch {
    if ($frontend) {
        Stop-Process -Id $frontend.Id -Force -ErrorAction SilentlyContinue
    }
    Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue
    throw $_
}