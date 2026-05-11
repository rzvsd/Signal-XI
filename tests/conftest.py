from __future__ import annotations

import os
import shutil
from pathlib import Path


def pytest_configure() -> None:
    runtime_dir = Path(".pytest_cache") / "signal_xi_runtime"
    if runtime_dir.exists():
        shutil.rmtree(runtime_dir)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    env_file = runtime_dir / ".env"
    env_file.write_text("", encoding="utf-8")

    os.environ["SIGNAL_XI_ENV_FILE"] = str(env_file)
    os.environ["DATA_DIR"] = str(runtime_dir / "data")
    os.environ["REPORT_DIR"] = str(runtime_dir / "reports")
    os.environ["DATABASE_URL"] = f"sqlite:///{(runtime_dir / 'signal_xi.db').as_posix()}"
    os.environ["FOOTBALL_DATA_ORG_API_KEY"] = ""
    os.environ["THE_ODDS_API_KEY"] = ""
    os.environ["API_FOOTBALL_KEY"] = ""
