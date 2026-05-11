param(
    [string]$TaskName = "Signal XI Production Run",
    [double]$Bankroll = 1000,
    [int]$Limit = 100,
    [int]$IntervalMinutes = 60,
    [switch]$Weekly,
    [string]$DaysOfWeek = "Monday",
    [string]$At = "00:00",
    [int]$TimeoutMinutes = 45,
    [switch]$PlacePaper
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ScriptPath = Join-Path $PSScriptRoot "run_production.ps1"

$arguments = @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-File", "`"$ScriptPath`"",
    "-Bankroll", "$Bankroll",
    "-Limit", "$Limit"
)

if ($PlacePaper) {
    $arguments += "-PlacePaper"
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument ($arguments -join " ") -WorkingDirectory $RepoRoot
$scheduleMode = if ($Weekly) { "weekly" } else { "interval" }
if ($Weekly) {
    $atTime = [datetime]::Today.Add([TimeSpan]::Parse($At))
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $DaysOfWeek -At $atTime
} else {
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
        -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes)
}
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes $TimeoutMinutes)

$task = Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force

$EvidenceDir = Join-Path $RepoRoot "reports\scheduler"
$EvidencePath = Join-Path $EvidenceDir "task_registration_latest.json"
New-Item -ItemType Directory -Path $EvidenceDir -Force | Out-Null

$registrationEvidence = [ordered]@{
    task_name = $TaskName
    repo_root = $RepoRoot
    script_path = $ScriptPath
    schedule_mode = $scheduleMode
    interval_minutes = $IntervalMinutes
    days_of_week = if ($Weekly) { $DaysOfWeek } else { $null }
    at = if ($Weekly) { $At } else { $null }
    timezone_note = "Scheduled Task times use the laptop local timezone. On this laptop that is Romania time when Windows is set to Romania."
    fixture_window = "run_production.ps1 computes date_from today and date_to today + 7 days at run time."
    weekly_review = "signal-digest includes previous 7 days paper ROI from the local SQLite ledger."
    timeout_minutes = $TimeoutMinutes
    multiple_instances = "IgnoreNew"
    execution_limit = "PT$($TimeoutMinutes)M"
    registered_state = $task.State.ToString()
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    next_run_hint = if ($Weekly) { "Task runs weekly on $DaysOfWeek at $At local laptop time." } else { "Task starts once in about one minute, then repeats by interval." }
    scheduler_evidence = "reports/scheduler/task_registration_latest.json"
}

$registrationEvidenceJson = $registrationEvidence | ConvertTo-Json -Depth 4
$registrationEvidenceJson | Set-Content -LiteralPath $EvidencePath -Encoding UTF8
$registrationEvidenceJson
