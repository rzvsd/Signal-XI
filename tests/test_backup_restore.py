from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from fp.api.services import ProductReadService


def _write_backup_zip(path: Path, members: dict[str, bytes], manifest_paths: list[str] | None = None) -> None:
    manifest_files = []
    for member in manifest_paths or list(members):
        data = members[member]
        manifest_files.append(
            {
                "path": member,
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for member, data in members.items():
            archive.writestr(member, data)
        archive.writestr(
            "backup_manifest.json",
            json.dumps({"file_count": len(manifest_files), "files": manifest_files}),
        )


@pytest.mark.parametrize(
    ("member", "expected_error"),
    [
        ("../outside.txt", "path traversal"),
        ("/absolute.txt", "absolute"),
        ("C:/data/file.txt", "Windows drive"),
        ("C:\\data\\file.txt", "backslashes"),
    ],
)
def test_backup_verify_rejects_unsafe_manifest_paths(tmp_path: Path, member: str, expected_error: str) -> None:
    backup_path = tmp_path / "unsafe.zip"
    _write_backup_zip(backup_path, {member: b"unsafe"})

    verified = ProductReadService().verify_backup(str(backup_path))

    assert verified["run_status"] == "BLOCKED"
    assert any(expected_error in error for error in verified["errors"])


def test_backup_verify_rejects_extra_unmanifested_zip_members(tmp_path: Path) -> None:
    backup_path = tmp_path / "extra.zip"
    _write_backup_zip(
        backup_path,
        {
            "data/expected.json": b'{"ok": true}',
            "data/unmanifested.json": b'{"surprise": true}',
        },
        manifest_paths=["data/expected.json"],
    )

    verified = ProductReadService().verify_backup(str(backup_path))

    assert verified["run_status"] == "BLOCKED"
    assert any("unmanifested members" in error for error in verified["errors"])


def test_backup_verify_reports_dry_restore_layout_evidence() -> None:
    service = ProductReadService()
    service.store.write_data("raw/sample/example.json", {"ok": True})
    service.store.write_report("production_run/latest.json", {"run_status": "READY"})
    backup = service.production_backup()

    verified = service.verify_backup(backup["backup_path"])

    assert verified["run_status"] == "READY"
    assert verified["dry_restore"]["status"] == "READY"
    assert verified["dry_restore"]["data_root_present"] is True
    assert verified["dry_restore"]["reports_root_present"] is True


def test_backup_verify_runs_sqlite_integrity_check_for_database_members(tmp_path: Path) -> None:
    db_path = tmp_path / "signal_xi.db"
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute("INSERT INTO sample (name) VALUES ('ok')")
        connection.commit()
    finally:
        connection.close()
    backup_path = tmp_path / "sqlite.zip"
    _write_backup_zip(backup_path, {"data/signal_xi.db": db_path.read_bytes()})

    verified = ProductReadService().verify_backup(str(backup_path))

    assert verified["run_status"] == "READY"
    sqlite_checks = verified["dry_restore"]["sqlite_integrity_checks"]
    assert sqlite_checks == [
        {
            "path": "data/signal_xi.db",
            "integrity_check": "ok",
            "error": None,
        }
    ]
