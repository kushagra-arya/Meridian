# Run from any directory. No activation or global installs.
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
function Invoke-MeridianPython {
    param([string]$Interpreter, [string[]]$Parameters)
    & $Interpreter @Parameters
    if ($LASTEXITCODE -ne 0) { throw "Python command failed ($LASTEXITCODE)" }
}
try {
    $python = '.\.venv\Scripts\python.exe'
    $check = "import sys; sys.exit(0 if sys.version_info[:3] == (3,12,10) else 'Use CPython 3.12.10')"
    if (-not (Test-Path -LiteralPath $python)) {
        Invoke-MeridianPython 'python' @('-c', $check)
        Invoke-MeridianPython 'python' @('-m','venv','.venv')
    }
    Invoke-MeridianPython $python @('-c', $check)
    Invoke-MeridianPython $python @('-m','pip','install','--disable-pip-version-check','--only-binary=:all:','pip==26.2','setuptools==84.1.0','wheel==0.46.2')
    Invoke-MeridianPython $python @('-m','pip','install','--disable-pip-version-check','--no-build-isolation','-e','.')
    Invoke-MeridianPython $python @('-m','pip','check')
} finally {
    Pop-Location
}
