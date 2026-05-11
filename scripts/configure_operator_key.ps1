param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvPath = Join-Path $RepoRoot ".env"

function New-SignalXiKey {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
    } finally {
        $rng.Dispose()
    }
    return [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}

if (-not (Test-Path -LiteralPath $EnvPath)) {
    Copy-Item -LiteralPath (Join-Path $RepoRoot ".env.example") -Destination $EnvPath
}

$lines = [System.Collections.Generic.List[string]]::new()
$existingKey = $null
$found = $false
foreach ($line in Get-Content -LiteralPath $EnvPath) {
    if ($line -match "^\s*SIGNAL_XI_API_KEY\s*=") {
        $found = $true
        $existingKey = ($line -split "=", 2)[1].Trim()
        if ($existingKey -and -not $Force) {
            $lines.Add($line)
        } else {
            $lines.Add("SIGNAL_XI_API_KEY=$(New-SignalXiKey)")
        }
    } else {
        $lines.Add($line)
    }
}

if ($found -and $existingKey -and -not $Force) {
    Write-Output "SIGNAL_XI_API_KEY already configured. No secret was printed."
    exit 0
}

if (-not $found) {
    $lines.Add("SIGNAL_XI_API_KEY=$(New-SignalXiKey)")
}

$backupPath = "$EnvPath.operator-key-backup"
if (Test-Path -LiteralPath $EnvPath) {
    Copy-Item -LiteralPath $EnvPath -Destination $backupPath -Force
}

Set-Content -LiteralPath $EnvPath -Value $lines -Encoding UTF8
Write-Output "SIGNAL_XI_API_KEY configured in .env. No secret was printed."
Write-Output "Previous .env copy: $backupPath"
Write-Output "Recreate Docker with: docker compose up -d --force-recreate"
