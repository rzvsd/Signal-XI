param(
    [string]$HostName = "127.0.0.1",
    [int]$Port = 8000,
    [switch]$Reload
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$argsList = @(
    "-m", "uvicorn",
    "fp.api.main:app",
    "--host", $HostName,
    "--port", "$Port"
)

if ($Reload) {
    $argsList += "--reload"
}

python @argsList
