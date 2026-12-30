# Checks this computer, prepares what is missing and starts SolarTrust. Never deletes data.
param([int]$Port = 8000, [switch]$Offline, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$py = '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
  $launcher = Get-Command py -ErrorAction SilentlyContinue
  if (-not $launcher) { Write-Host 'Python 3.12 is missing. Install it from https://www.python.org/downloads/ and run this again.' -ForegroundColor Red; exit 1 }
  Write-Host 'Creating the Python environment (once, needs internet)'
  py -3.12 -m venv .venv
  if ($LASTEXITCODE -ne 0) { Write-Host 'Python 3.12 is needed. See SETUP_GUIDE.md.' -ForegroundColor Red; exit 1 }
}
& $py -c 'import fastapi, xgboost, pvlib' 2>$null
if ($LASTEXITCODE -ne 0) { Write-Host 'Installing Python packages (once, needs internet)'; & $py -m pip install --require-hashes -r backend\requirements.txt; if ($LASTEXITCODE -ne 0) { exit 1 } }
if (-not (Test-Path 'frontend\dist\index.html')) {
  if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Write-Host 'Node.js is needed once to build the interface: https://nodejs.org/' -ForegroundColor Red; exit 1 }
  if (-not (Test-Path 'frontend\node_modules')) { npm ci --prefix frontend }
  npm run build --prefix frontend
  if ($LASTEXITCODE -ne 0) { exit 1 }
}
& $py scripts\solartrust.py preflight --port $Port
if ($LASTEXITCODE -ne 0) { Write-Host 'Fix the line that says FAIL, then run this again.' -ForegroundColor Red; exit 1 }
$a = @('scripts\solartrust.py', 'start', '--port', $Port)
if (-not $NoBrowser) { $a += '--open' }
if ($Offline) { $a += '--offline' }
& $py @a
