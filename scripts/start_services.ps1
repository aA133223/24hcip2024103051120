param(
  [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
)

$ErrorActionPreference = "Stop"

$Runtime   = Join-Path $ProjectRoot ".runtime"
$MysqlBin  = Join-Path $Runtime "mysql\bin"
$DataDir   = Join-Path $Runtime "mysql-data"
$Ini       = Join-Path $ProjectRoot "scripts\my-3308.ini"
$RedisExe  = Join-Path $Runtime "redis\redis-server.exe"
$RedisConf = Join-Path $ProjectRoot "scripts\redis-6380.conf"
$RedisDir  = Join-Path $Runtime "redis-data"
$RedisLog  = Join-Path $Runtime "redis.log"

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

if (-not (Test-Path $DataDir)) {
  throw "mysql data dir not found: $DataDir, run scripts\init_mysql.ps1 first"
}
if (-not (Test-Path $RedisDir)) {
  New-Item -ItemType Directory -Path $RedisDir -Force | Out-Null
}

if (Test-PortListening 3308) {
  Write-Host "MySQL already listening on 3308, skip"
} else {
  $mysqlArgs = @(
    "--defaults-file=$Ini",
    "--basedir=$(Join-Path $Runtime 'mysql')",
    "--datadir=$DataDir",
    "--log-error=$(Join-Path $DataDir 'err.log')"
  )
  Start-Process -FilePath (Join-Path $MysqlBin "mysqld.exe") -ArgumentList $mysqlArgs -WindowStyle Hidden
  if (Wait-Port 3308 30) { Write-Host "MySQL started: 127.0.0.1:3308" }
  else { throw "mysql start timeout, see $DataDir\err.log" }
}

if (Test-PortListening 6380) {
  Write-Host "Redis already listening on 6380, skip"
} else {
  $redisArgs = @(
    "`"$RedisConf`"",
    "--dir `"$RedisDir`"",
    "--logfile `"$RedisLog`""
  )
  Start-Process -FilePath $RedisExe -ArgumentList $redisArgs -WindowStyle Hidden
  if (Wait-Port 6380 15) { Write-Host "Redis started: 127.0.0.1:6380" }
  else { throw "redis start timeout, see $RedisLog" }
}
