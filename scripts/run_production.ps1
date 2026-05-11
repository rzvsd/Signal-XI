param(
    [double]$Bankroll = 1000,
    [int]$Limit = 100,
    [switch]$PlacePaper,
    [switch]$SkipSync,
    [string]$DateFrom,
    [string]$DateTo,
    [int]$TimeoutSeconds = 2700
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$SchedulerDir = Join-Path $RepoRoot "reports\scheduler"
New-Item -ItemType Directory -Force -Path $SchedulerDir | Out-Null

$StartedAt = Get-Date
$WindowStart = if ($DateFrom) { $DateFrom } else { $StartedAt.Date.ToString("yyyy-MM-dd") }
$WindowEnd = if ($DateTo) { $DateTo } else { $StartedAt.Date.AddDays(7).ToString("yyyy-MM-dd") }
$Stamp = $StartedAt.ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$RunLogPath = Join-Path $SchedulerDir "signal_xi_task_$Stamp.log"
$LatestPath = Join-Path $SchedulerDir "latest.json"
$LockPath = Join-Path $SchedulerDir "production_run.lock"
$CommandResults = @()
$Warnings = @()
$Errors = @()
$RecoveredStaleLock = $false
$OwnsLock = $false

function Write-SchedulerEvidence {
    param(
        [string]$Status,
        [int]$ExitCode
    )

    $endedAt = Get-Date
    $payload = [ordered]@{
        run_status = $Status
        started_at = $StartedAt.ToUniversalTime().ToString("o")
        ended_at = $endedAt.ToUniversalTime().ToString("o")
        duration_seconds = [math]::Round(($endedAt - $StartedAt).TotalSeconds, 3)
        exit_code = $ExitCode
        log_path = $RunLogPath
        lock_path = $LockPath
        stale_lock_recovered = $RecoveredStaleLock
        bankroll = $Bankroll
        limit = $Limit
        place_paper = [bool]$PlacePaper
        skip_sync = [bool]$SkipSync
        fixture_window = [ordered]@{
            date_from = $WindowStart
            date_to = $WindowEnd
            scope = "next_7_days"
            timezone_note = "Computed from the laptop local timezone."
        }
        weekly_review = [ordered]@{
            previous_days = 7
            digest = "reports/signal_digest/latest.md"
        }
        timeout_seconds = $TimeoutSeconds
        commands = $CommandResults
        warnings = $Warnings
        errors = $Errors
        artifacts = [ordered]@{
            production_readiness = "reports/production_readiness/latest.json"
            production_run = "reports/production_run/latest.json"
            backup = "reports/backups/latest.json"
            backup_verify = "reports/backups/verify_latest.json"
            signal_digest = "reports/signal_digest/latest.md"
            scheduler = "reports/scheduler/latest.json"
        }
    }
    $payload | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $LatestPath -Encoding UTF8
}

function ConvertTo-ArgumentString {
    param([string[]]$Items)
    $quoted = foreach ($item in $Items) {
        if ($item -match '[\s"]') {
            '"' + ($item -replace '"', '\"') + '"'
        } else {
            $item
        }
    }
    return ($quoted -join " ")
}

function Invoke-SignalXiCommand {
    param(
        [string]$Name,
        [string[]]$Arguments
    )

    $stdoutPath = Join-Path $SchedulerDir "$Stamp.$Name.stdout.log"
    $stderrPath = Join-Path $SchedulerDir "$Stamp.$Name.stderr.log"
    $commandPath = Join-Path $SchedulerDir "$Stamp.$Name.cmd"
    $started = Get-Date
    $process = New-Object System.Diagnostics.Process
    $commandBody = @(
        "@echo off",
        "cd /d `"$RepoRoot`"",
        "python $(ConvertTo-ArgumentString $Arguments) 1> `"$stdoutPath`" 2> `"$stderrPath`"",
        "exit /b %ERRORLEVEL%"
    )
    $commandBody | Set-Content -LiteralPath $commandPath -Encoding ASCII
    $process.StartInfo.FileName = "cmd.exe"
    $process.StartInfo.Arguments = "/d /c `"$commandPath`""
    $process.StartInfo.WorkingDirectory = $RepoRoot
    $process.StartInfo.UseShellExecute = $false
    $process.StartInfo.CreateNoWindow = $true
    [void]$process.Start()

    $completed = $process.WaitForExit($TimeoutSeconds * 1000)
    if (-not $completed) {
        try { $process.Kill() } catch {}
        $result = [ordered]@{
            name = $Name
            status = "TIMED_OUT"
            exit_code = 124
            duration_seconds = [math]::Round(((Get-Date) - $started).TotalSeconds, 3)
            stdout_path = $stdoutPath
            stderr_path = $stderrPath
        }
        $script:CommandResults += $result
        throw "Command timed out: $Name"
    }

    $process.WaitForExit()
    $result = [ordered]@{
        name = $Name
        status = if ($process.ExitCode -eq 0) { "READY" } else { "FAILED" }
        exit_code = $process.ExitCode
        duration_seconds = [math]::Round(((Get-Date) - $started).TotalSeconds, 3)
        stdout_path = $stdoutPath
        stderr_path = $stderrPath
    }
    $script:CommandResults += $result
    if ($process.ExitCode -ne 0) {
        throw "Command failed: $Name exit=$($process.ExitCode)"
    }
}

try {
    if (Test-Path -LiteralPath $LockPath) {
        try {
            $lock = Get-Content -LiteralPath $LockPath -Raw | ConvertFrom-Json
            $existingPid = [int]$lock.pid
            if (Get-Process -Id $existingPid -ErrorAction SilentlyContinue) {
                $Warnings += "Existing production run is still active with PID $existingPid."
                Write-SchedulerEvidence -Status "SKIPPED_OVERLAP" -ExitCode 0
                exit 0
            }
            $RecoveredStaleLock = $true
            $Warnings += "Recovered stale scheduler lock for PID $existingPid."
        } catch {
            $RecoveredStaleLock = $true
            $Warnings += "Recovered unreadable stale scheduler lock."
        }
    }

    [ordered]@{
        pid = $PID
        started_at = $StartedAt.ToUniversalTime().ToString("o")
        log_path = $RunLogPath
    } | ConvertTo-Json | Set-Content -LiteralPath $LockPath -Encoding UTF8
    $OwnsLock = $true

    "Signal XI scheduler run started $($StartedAt.ToUniversalTime().ToString("o"))" |
        Set-Content -LiteralPath $RunLogPath -Encoding UTF8

    Invoke-SignalXiCommand -Name "readiness_before" -Arguments @("-m", "fp.cli.main", "production-readiness")

    $productionArgs = @(
        "-m", "fp.cli.main",
        "production-run",
        "--bankroll", "$Bankroll",
        "--limit", "$Limit",
        "--date-from", "$WindowStart",
        "--date-to", "$WindowEnd"
    )
    if ($PlacePaper) { $productionArgs += "--place-paper" }
    if ($SkipSync) { $productionArgs += "--skip-sync" }
    Invoke-SignalXiCommand -Name "production_run" -Arguments $productionArgs

    Invoke-SignalXiCommand -Name "readiness_after" -Arguments @("-m", "fp.cli.main", "production-readiness")
    Invoke-SignalXiCommand -Name "backup" -Arguments @("-m", "fp.cli.main", "production-backup")
    Invoke-SignalXiCommand -Name "backup_verify" -Arguments @("-m", "fp.cli.main", "production-backup-verify")
    Invoke-SignalXiCommand -Name "signal_digest" -Arguments @("-m", "fp.cli.main", "signal-digest")

    Write-SchedulerEvidence -Status "READY" -ExitCode 0
    exit 0
} catch {
    $Errors += $_.Exception.Message
    Write-SchedulerEvidence -Status "FAILED" -ExitCode 1
    throw
} finally {
    if ($OwnsLock -and (Test-Path -LiteralPath $LockPath)) {
        Remove-Item -LiteralPath $LockPath -Force
    }
}
