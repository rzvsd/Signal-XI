param(
    [string]$BaseUrl = "http://127.0.0.1:8000",
    [string]$TaskName = "Signal XI Production Run"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvPath = Join-Path $RepoRoot ".env"
$OutputDir = Join-Path $RepoRoot "reports\ops_doctor"
$OutputPath = Join-Path $OutputDir "latest.json"
$Checks = @()
$Errors = @()
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

function Add-DoctorCheck {
    param(
        [string]$Name,
        [string]$Status,
        [string]$Summary,
        [object]$Details = $null
    )
    $script:Checks += [ordered]@{
        name = $Name
        status = $Status
        summary = $Summary
        details = $Details
    }
}

function Read-OperatorKey {
    if (-not (Test-Path -LiteralPath $EnvPath)) {
        return $null
    }
    foreach ($line in Get-Content -LiteralPath $EnvPath) {
        if ($line -match "^\s*SIGNAL_XI_API_KEY\s*=") {
            return ($line -split "=", 2)[1].Trim().Trim('"').Trim("'")
        }
    }
    return $null
}

$operatorKey = Read-OperatorKey
if (-not $operatorKey) {
    Add-DoctorCheck -Name "operator_key" -Status "BLOCKED" -Summary "SIGNAL_XI_API_KEY is not configured."
} else {
    Add-DoctorCheck -Name "operator_key" -Status "READY" -Summary "Operator API key is configured."
}

try {
    $health = Invoke-RestMethod -Uri "$BaseUrl/health" -TimeoutSec 20
    $healthStatus = if ($health.status -eq "ok") { "READY" } else { "BLOCKED" }
    Add-DoctorCheck -Name "api_health" -Status $healthStatus -Summary "API health returned $($health.status)." -Details @{
        app = $health.app
        api_auth_configured = $health.api_auth_configured
    }
} catch {
    $Errors += $_.Exception.Message
    Add-DoctorCheck -Name "api_health" -Status "BLOCKED" -Summary "API health request failed."
}

$operatorState = $null
if ($operatorKey) {
    try {
        $operatorState = Invoke-RestMethod -Uri "$BaseUrl/operator/state" -Headers @{
            "x-signal-xi-key" = $operatorKey
        } -TimeoutSec 30
        Add-DoctorCheck -Name "operator_state" -Status "READY" -Summary "Protected operator state is reachable."
    } catch {
        $Errors += $_.Exception.Message
        Add-DoctorCheck -Name "operator_state" -Status "BLOCKED" -Summary "Protected operator state request failed."
    }
}

if ($operatorState) {
    $artifacts = $operatorState.artifacts
    $readiness = $artifacts.readiness.payload.run_status
    Add-DoctorCheck -Name "production_readiness" -Status $readiness -Summary "Production readiness is $readiness."

    $production = $artifacts.production_run.payload.run_status
    Add-DoctorCheck -Name "production_run" -Status $production -Summary "Latest production run is $production."

    $scheduler = $artifacts.scheduler_latest.payload.run_status
    Add-DoctorCheck -Name "scheduler_latest" -Status $scheduler -Summary "Latest scheduler run is $scheduler."

    $registration = $artifacts.scheduler_registration.payload.registered_state
    $registrationStatus = if ($registration -eq "Ready" -or $registration -eq "Running") { "READY" } else { "BLOCKED" }
    Add-DoctorCheck -Name "scheduler_registration" -Status $registrationStatus -Summary "Scheduled task registration state is $registration."

    $backup = $artifacts.backup_verify.payload
    $backupStatus = if ($backup.run_status -eq "READY" -and $backup.dry_restore.status -eq "READY") { "READY" } else { "BLOCKED" }
    Add-DoctorCheck -Name "backup_verify" -Status $backupStatus -Summary "Backup verification is $($backup.run_status), dry restore is $($backup.dry_restore.status)."
}

try {
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
    $taskInfo = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction Stop
    $taskStatus = if ($task.State -in @("Ready", "Running") -and $taskInfo.LastTaskResult -eq 0) { "READY" } else { "WARN" }
    Add-DoctorCheck -Name "windows_task" -Status $taskStatus -Summary "Windows task state is $($task.State), last result $($taskInfo.LastTaskResult)." -Details @{
        task_name = $TaskName
        state = $task.State.ToString()
        last_run_time = $taskInfo.LastRunTime.ToString("o")
        next_run_time = $taskInfo.NextRunTime.ToString("o")
        last_task_result = $taskInfo.LastTaskResult
        triggers = @($task.Triggers | ForEach-Object {
            [ordered]@{
                type = $_.CimClass.CimClassName
                enabled = $_.Enabled
                start_boundary = $_.StartBoundary
                days_of_week = $_.DaysOfWeek
            }
        })
    }
} catch {
    $Errors += $_.Exception.Message
    Add-DoctorCheck -Name "windows_task" -Status "BLOCKED" -Summary "Windows Scheduled Task is not registered."
}

$statuses = @($Checks | ForEach-Object { $_.status })
$runStatus = if ($statuses -contains "BLOCKED" -or $statuses -contains "ERROR") {
    "BLOCKED"
} elseif ($statuses -contains "WARN" -or $statuses -contains "MISSING") {
    "WARN"
} else {
    "READY"
}

$payload = [ordered]@{
    run_status = $runStatus
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    base_url = $BaseUrl
    task_name = $TaskName
    checks = $Checks
    errors = $Errors
    artifact_path = "reports/ops_doctor/latest.json"
}

$payloadJson = $payload | ConvertTo-Json -Depth 10
$payloadJson | Set-Content -LiteralPath $OutputPath -Encoding UTF8
$payloadJson

if ($runStatus -eq "BLOCKED") {
    exit 1
}
