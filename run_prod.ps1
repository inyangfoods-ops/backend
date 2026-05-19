param(
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8080,
    [int]$Threads = 4
)

$projectRoot = $PSScriptRoot
$waitressExe = Join-Path $projectRoot "venv\Scripts\waitress-serve.exe"

if (-not (Test-Path $waitressExe)) {
    throw "Waitress is not installed. Run 'venv\Scripts\pip.exe install -r requirements.txt' first."
}

Push-Location $projectRoot
try {
    & $waitressExe "--listen=$($BindHost):$Port" "--threads=$Threads" "ettefoods.wsgi:application"
}
finally {
    Pop-Location
}
