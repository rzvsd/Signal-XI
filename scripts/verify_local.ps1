$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

function Invoke-CheckedCommand {
    param([string[]]$Arguments)

    & $Arguments[0] @($Arguments[1..($Arguments.Length - 1)])
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code ${LASTEXITCODE}: $($Arguments -join ' ')"
    }
}

Invoke-CheckedCommand @("python", "-m", "pytest", "-q")
Invoke-CheckedCommand @("python", "-m", "ruff", "check", ".")
Invoke-CheckedCommand @("python", "-m", "compileall", "-q", "src", "tests")
