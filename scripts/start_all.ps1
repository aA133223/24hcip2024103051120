param(
  [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
)

$ErrorActionPreference = "Stop"

# 1) MySQL(3308) + Redis(6380)
& (Join-Path $PSScriptRoot "start_services.ps1") -ProjectRoot $ProjectRoot

$Py = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
  throw "venv python not found: $Py (create .venv and install requirements first)"
}

$LogDir = Join-Path $ProjectRoot ".runtime\logs"
if (-not (Test-Path $LogDir)) {
  New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}

function Test-PortListening([int]$Port) {
  $lines = netstat -ano | Select-String -Pattern "LISTENING"
  foreach ($line in $lines) {
    $parts = @($line.Line -split "\s+" | Where-Object { $_ })
    if ($parts.Count -ge 2 -and $parts[1] -match ":$Port$") { return $true }
  }
  return $false
}

function Wait-Port([int]$Port, [int]$Seconds) {
  for ($i = 0; $i -lt ($Seconds * 2); $i++) {
    if (Test-PortListening $Port) { return $true }
    Start-Sleep -Milliseconds 500
  }
  return $false
}

function Get-ProjectPython([string]$Pattern) {
  return @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -match $Pattern })
}

# 2) Web(5000)
if (Test-PortListening 5000) {
  Write-Host "Web already listening on 5000, skip"
} else {
  Start-Process -FilePath $Py `
    -ArgumentList @((Join-Path $ProjectRoot "run.py")) `
    -WorkingDirectory $ProjectRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $LogDir "web.out.log") `
    -RedirectStandardError (Join-Path $LogDir "web.err.log")
  if (Wait-Port 5000 30) {
    Write-Host "Web started: http://127.0.0.1:5000/login"
  } else {
    throw "web start timeout, see $LogDir\web.err.log"
  }
}

# 3) archive worker
$workers = Get-ProjectPython "app\.archive_worker"
if ($workers.Count -gt 0) {
  Write-Host "archive worker already running (PID $($workers[0].ProcessId)), skip"
} else {
  Start-Process -FilePath $Py `
    -ArgumentList @("-m", "app.archive_worker") `
    -WorkingDirectory $ProjectRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $LogDir "worker.out.log") `
    -RedirectStandardError (Join-Path $LogDir "worker.err.log")
  Start-Sleep -Seconds 3
  $workers = Get-ProjectPython "app\.archive_worker"
  if ($workers.Count -gt 0) {
    Write-Host "archive worker started (PID $($workers[0].ProcessId))"
  } else {
    throw "archive worker failed to start, see $LogDir\worker.err.log"
  }
}

Write-Host ""
Write-Host "all services ready: MySQL 3308 / Redis 6380 / Web 5000 / archive worker"
Write-Host "open: http://127.0.0.1:5000/login"
