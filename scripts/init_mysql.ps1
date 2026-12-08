param(
  [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
)

$ErrorActionPreference = "Stop"

$Runtime  = Join-Path $ProjectRoot ".runtime"
$MysqlBin = Join-Path $Runtime "mysql\bin"
$DataDir  = Join-Path $Runtime "mysql-data"
$Ini      = Join-Path $ProjectRoot "scripts\my-3308.ini"

if (Test-Path $DataDir) {
  $entries = @(Get-ChildItem -Path $DataDir -Force)
  if ($entries.Count -gt 0) {
    throw "data dir not empty: $DataDir (delete it first for a fresh init)"
  }
} else {
  New-Item -ItemType Directory -Path $DataDir -Force | Out-Null
}

$initArgs = @(
  "--defaults-file=$Ini",
  "--basedir=$(Join-Path $Runtime 'mysql')",
  "--datadir=$DataDir",
  "--log-error=$(Join-Path $DataDir 'err.log')",
  "--initialize-insecure",
  "--console"
)

& (Join-Path $MysqlBin "mysqld.exe") @initArgs

if ($LASTEXITCODE -ne 0) {
  throw "mysql init failed, see $DataDir\err.log"
}

Write-Host "MySQL data dir initialized: $DataDir"
Write-Host "next: scripts\start_services.ps1, then run sql\01_schema.sql"
