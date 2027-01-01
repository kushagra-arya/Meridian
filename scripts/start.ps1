param(
    [ValidateRange(1024, 65535)][int]$ApiPort = 8765,
    [ValidateRange(1024, 65535)][int]$WebPort = 3140,
    [switch]$Production,
    [switch]$Check
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Missing .venv. Run scripts/setup.ps1 before starting MERIDIAN.'
}
$launchArgs = @('--api-port', $ApiPort, '--web-port', $WebPort)
if ($Production) { $launchArgs += '--production' }
if ($Check) { $launchArgs += '--check' }
& $python (Join-Path $PSScriptRoot 'start_workspace.py') @launchArgs
exit $LASTEXITCODE
