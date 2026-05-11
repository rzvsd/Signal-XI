from fp.cli.main import main


def test_cli_help_works(capsys) -> None:
    exit_code = main(["--help"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Signal XI CLI" in captured.out


def test_cli_health_outputs_status(capsys) -> None:
    exit_code = main(["health"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert '"status": "ok"' in captured.out


def test_cli_init_db_and_stored_matches(capsys) -> None:
    assert main(["init-db"]) == 0
    assert main(["ingest-sample"]) == 0
    assert main(["matches-stored"]) == 0
    captured = capsys.readouterr()
    assert '"database_path"' in captured.out
    assert '"count":' in captured.out
