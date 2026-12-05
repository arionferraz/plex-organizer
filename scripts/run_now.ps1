param(
    [switch]$DryRun,
    [switch]$NoTmdb,
    [switch]$VerboseLog,
    [string]$PythonPath = ""
)

$ErrorActionPreference = "Stop"

$ProjectDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RunScript = Join-Path $ProjectDir "run.py"

if (-not $PythonPath) {
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*\WindowsApps\*") {
        $PythonPath = $cmd.Source
    } else {
        $found = Get-Item @(
            "$env:LOCALAPPDATA\Programs\Python\Python*\python.exe",
            "C:\Program Files\Python*\python.exe",
            "C:\Python*\python.exe"
        ) -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
        if ($found) {
            $PythonPath = $found.FullName
        }
    }
}

if (-not $PythonPath) {
    throw "Python não encontrado. Instale com: winget install Python.Python.3.12"
}

$argsList = @($RunScript)
if ($DryRun) { $argsList += "--dry-run" }
if ($NoTmdb) { $argsList += "--no-tmdb" }
if ($VerboseLog) { $argsList += "--verbose" }

& $PythonPath @argsList
exit $LASTEXITCODE
