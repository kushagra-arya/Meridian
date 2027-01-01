# Native refresh entry point. Use one argument per token after -File.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$code = 2
Push-Location -LiteralPath $root
try {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'Missing interpreter'
    }
    & $python -m meridian refresh @args
    $code = $LASTEXITCODE
    if ($code -notin 0, 1, 2) { $code = 2 }
} catch {
    [Console]::Error.WriteLine('MERIDIAN refresh could not start. Check the local environment and permissions.')
    $code = 2
} finally {
    Pop-Location
}
exit $code
