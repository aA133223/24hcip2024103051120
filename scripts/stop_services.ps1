param(
  [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
)

$ErrorActionPreference = "Stop"

# Only stop processes listening on this project's ports (3308 / 6380).
# The system MySQL80 service on 3306 is left untouched.
function Get-PidsOnPort([int]$Port) {
  $pids = @()
  $lines = netstat -ano | Select-String -Pattern "LISTENING"
  foreach ($line in $lines) {
    $parts = @($line.Line -split "\s+" | Where-Object { $_ })
    if ($parts.Count -ge 5 -and $parts[1] -match ":$Port$") {
      $pids += [int]$parts[-1]
    }
  }
  return $pids | Sort-Object -Unique
}

foreach ($port in 3308, 6380) {
  $pids = Get-PidsOnPort $port
  if ($pids.Count -eq 0) {
    Write-Host "no listener on port $port"
    continue
  }
  foreach ($procId in $pids) {
    try {
      $proc = Get-Process -Id $procId -ErrorAction Stop
      Write-Host "stopping $($proc.ProcessName) (PID $procId) on port $port"
      Stop-Process -Id $procId -Force
    } catch {
      Write-Host "PID $procId no longer exists"
    }
  }
}
