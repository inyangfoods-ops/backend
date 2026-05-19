param(
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8000
)

$projectRoot = $PSScriptRoot
$pythonExe = Join-Path $projectRoot "venv\Scripts\python.exe"
$managePy = Join-Path $projectRoot "manage.py"

if (-not (Test-Path $pythonExe)) {
    throw "Project virtual environment Python was not found at venv\Scripts\python.exe."
}

if (-not (Test-Path $managePy)) {
    throw "manage.py was not found in the project root."
}

Push-Location $projectRoot
try {
    & $pythonExe $managePy runserver "${BindHost}:$Port"
}
finally {
    Pop-Location
}
