from pathlib import Path


def test_run_production_script_has_scheduler_guardrails() -> None:
    script = Path("scripts/run_production.ps1").read_text(encoding="utf-8")

    assert "reports\\scheduler" in script
    assert "production_run.lock" in script
    assert "SKIPPED_OVERLAP" in script
    assert "TimeoutSeconds" in script
    assert "$WindowStart" in script
    assert "$WindowEnd" in script
    assert '"--date-from", "$WindowStart"' in script
    assert '"--date-to", "$WindowEnd"' in script
    assert "signal-digest" in script
    assert "previous_days = 7" in script
    assert "TIMED_OUT" in script
    assert "production-readiness" in script
    assert "production-run" in script
    assert "production-backup" in script
    assert "production-backup-verify" in script
    assert "Remove-Item -LiteralPath $LockPath -Force" in script


def test_register_production_task_has_no_overlap_and_timeout() -> None:
    script = Path("scripts/register_production_task.ps1").read_text(encoding="utf-8")

    assert "run_production.ps1" in script
    assert "TimeoutMinutes" in script
    assert "[switch]$Weekly" in script
    assert '$DaysOfWeek = "Monday"' in script
    assert '$At = "00:00"' in script
    assert "New-ScheduledTaskTrigger -Weekly" in script
    assert "-MultipleInstances IgnoreNew" in script
    assert "-ExecutionTimeLimit" in script
    assert "task_registration_latest.json" in script
    assert "Set-Content -LiteralPath $EvidencePath" in script
    assert "task_name = $TaskName" in script
    assert "repo_root = $RepoRoot" in script
    assert "script_path = $ScriptPath" in script
    assert "interval_minutes = $IntervalMinutes" in script
    assert "schedule_mode = $scheduleMode" in script
    assert "days_of_week = if ($Weekly)" in script
    assert "weekly_review" in script
    assert "timeout_minutes = $TimeoutMinutes" in script
    assert 'multiple_instances = "IgnoreNew"' in script
    assert 'execution_limit = "PT$($TimeoutMinutes)M"' in script
    assert "registered_state = $task.State.ToString()" in script
    assert 'generated_at = (Get-Date).ToUniversalTime().ToString("o")' in script
