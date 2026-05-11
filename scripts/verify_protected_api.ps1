param(
    [string]$BaseUrl = "http://127.0.0.1:8000"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvPath = Join-Path $RepoRoot ".env"

if (-not (Test-Path -LiteralPath $EnvPath)) {
    throw ".env does not exist. Run scripts\configure_operator_key.ps1 first."
}

$operatorKey = $null
foreach ($line in Get-Content -LiteralPath $EnvPath) {
    if ($line -match "^\s*SIGNAL_XI_API_KEY\s*=") {
        $operatorKey = ($line -split "=", 2)[1].Trim().Trim('"').Trim("'")
        break
    }
}

if (-not $operatorKey) {
    throw "SIGNAL_XI_API_KEY is not configured. Run scripts\configure_operator_key.ps1 first."
}

$health = Invoke-RestMethod -Uri "$BaseUrl/health"
$headers = @{
    "x-signal-xi-key" = $operatorKey
}
$readiness = Invoke-RestMethod -Uri "$BaseUrl/operations/production-readiness" -Headers $headers
$backup = Invoke-RestMethod -Method Post -Uri "$BaseUrl/operations/backup" -Headers @{
    "x-signal-xi-key" = $operatorKey
}

[PSCustomObject]@{
    health_status = $health.status
    api_auth_configured = $health.api_auth_configured
    readiness_status = $readiness.run_status
    backup_status = $backup.run_status
    backup_artifact = $backup.artifact_path
}
