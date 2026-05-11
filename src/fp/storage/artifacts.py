from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fp.config import Settings, load_settings


def json_default(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "value"):
        return value.value
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


class ArtifactStore:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or load_settings()
        self.data_dir = self.settings.data_dir
        self.report_dir = self.settings.report_dir

    def ensure(self) -> None:
        for path in (
            self.data_dir / "raw" / "sample",
            self.data_dir / "standardized",
            self.data_dir / "predictions",
            self.data_dir / "reviews",
            self.report_dir / "backtests",
            self.report_dir / "educational_benchmarks",
        ):
            path.mkdir(parents=True, exist_ok=True)

    def write_json(self, path: Path, payload: Any) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=json_default), encoding="utf-8")
        return path

    def read_json(self, path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8"))

    def write_data(self, relative: str, payload: Any) -> Path:
        self.ensure()
        return self.write_json(self.data_dir / relative, payload)

    def write_report(self, relative: str, payload: Any) -> Path:
        self.ensure()
        return self.write_json(self.report_dir / relative, payload)
