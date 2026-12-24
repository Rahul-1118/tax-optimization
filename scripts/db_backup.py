"""Safe SQLite online backup, checksum verification, and restore utility.

Uses Python's built-in ``sqlite3.Connection.backup()`` API so backups remain
consistent even while the application is reading or writing. Never overwrites
an existing destination database unless ``--force`` is explicitly passed.

Examples (Windows PowerShell):
    .venv\\Scripts\\python.exe scripts\\db_backup.py backup
    .venv\\Scripts\\python.exe scripts\\db_backup.py verify backups\\tax_planner_YYYYMMDD_HHMMSS.db
    .venv\\Scripts\\python.exe scripts\\db_backup.py restore backups\\file.db --target temp_restore.db
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_SOURCE_DB = Path("instance") / "tax_planner.db"
DEFAULT_BACKUP_DIR = Path("backups")


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file without loading it fully into RAM."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sqlite_integrity(db_path: Path) -> dict[str, Any]:
    """Run read-only SQLite integrity and schema summary checks."""
    if not db_path.exists():
        raise FileNotFoundError(f"Database file not found: {db_path}")

    conn = sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        conn.execute("PRAGMA foreign_keys=ON;")
        integrity = conn.execute("PRAGMA integrity_check;").fetchall()
        fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
        tables = sorted(
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        )
        counts = {
            table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            for table in tables
        }
    finally:
        conn.close()

    ok = integrity == [("ok",)] and len(fk_violations) == 0
    return {
        "ok": ok,
        "integrity_check": [row[0] for row in integrity],
        "foreign_key_violations": len(fk_violations),
        "table_count": len(tables),
        "tables": counts,
    }


def backup_sqlite(
    source_db: Path,
    backup_path: Path,
    *,
    write_checksum: bool = True,
) -> dict[str, Any]:
    """Create an atomic online SQLite backup and verify its integrity."""
    if not source_db.exists():
        raise FileNotFoundError(f"Source database does not exist: {source_db}")

    backup_path.parent.mkdir(parents=True, exist_ok=True)
    if backup_path.exists():
        raise FileExistsError(f"Backup destination already exists: {backup_path}")

    src_conn = sqlite3.connect(f"file:{source_db.resolve().as_posix()}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(backup_path)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    verification = verify_sqlite_integrity(backup_path)
    if not verification["ok"]:
        raise RuntimeError(f"Backup integrity verification failed: {verification}")

    checksum = sha256_file(backup_path)
    checksum_file: Path | None = None
    if write_checksum:
        checksum_file = backup_path.with_suffix(backup_path.suffix + ".sha256")
        checksum_file.write_text(f"{checksum}  {backup_path.name}\n", encoding="utf-8")

    return {
        "backup_path": str(backup_path),
        "checksum_file": str(checksum_file) if checksum_file else None,
        "sha256": checksum,
        "size_bytes": backup_path.stat().st_size,
        "verification": verification,
    }


def restore_and_verify(
    backup_path: Path,
    target_path: Path,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Restore a SQLite backup to ``target_path`` and verify integrity/checksum."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_path}")

    checksum_file = backup_path.with_suffix(backup_path.suffix + ".sha256")
    checksum_verified: bool | None = None
    if checksum_file.exists():
        expected = checksum_file.read_text(encoding="utf-8").strip().split()[0]
        actual = sha256_file(backup_path)
        if expected != actual:
            raise RuntimeError("Backup SHA-256 checksum mismatch! Aborting restore.")
        checksum_verified = True

    if target_path.exists() and not force:
        raise FileExistsError(
            f"Target already exists: {target_path}. Use a new path or pass --force explicitly."
        )

    target_path.parent.mkdir(parents=True, exist_ok=True)
    # Restore into temp sibling first, verify, then atomically replace target.
    temp_target = target_path.with_suffix(target_path.suffix + ".restoring")
    if temp_target.exists():
        temp_target.unlink()

    shutil.copy2(backup_path, temp_target)
    verification = verify_sqlite_integrity(temp_target)
    if not verification["ok"]:
        temp_target.unlink(missing_ok=True)
        raise RuntimeError(f"Restored database failed integrity check: {verification}")

    temp_target.replace(target_path)
    return {
        "restored_path": str(target_path),
        "checksum_verified": checksum_verified,
        "verification": verification,
    }


def prune_old_backups(backup_dir: Path, keep_last: int) -> list[str]:
    """Remove oldest timestamped ``tax_planner_*.db`` backups beyond ``keep_last``."""
    if keep_last < 1:
        raise ValueError("keep_last must be >= 1")
    files = sorted(
        backup_dir.glob("tax_planner_*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed: list[str] = []
    for stale in files[keep_last:]:
        stale.unlink(missing_ok=True)
        stale.with_suffix(stale.suffix + ".sha256").unlink(missing_ok=True)
        removed.append(stale.name)
    return removed


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SQLite backup & restore utility")
    sub = parser.add_subparsers(dest="command", required=True)

    bkp = sub.add_parser("backup", help="Create an atomic verified backup")
    bkp.add_argument("--source", type=Path, default=DEFAULT_SOURCE_DB)
    bkp.add_argument("--dest-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    bkp.add_argument("--keep-last", type=int, default=0, help="Optional retention count")

    ver = sub.add_parser("verify", help="Verify SQLite integrity of a DB/backup file")
    ver.add_argument("path", type=Path)

    rst = sub.add_parser("restore", help="Restore a backup safely to a target path")
    rst.add_argument("backup", type=Path)
    rst.add_argument("--target", type=Path, required=True)
    rst.add_argument("--force", action="store_true", help="Overwrite target if it exists")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    if args.command == "backup":
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
        dest = args.dest_dir / f"tax_planner_{stamp}.db"
        result = backup_sqlite(args.source, dest)
        print(f"Backup OK: {result['backup_path']} ({result['size_bytes']} bytes)")
        print(f"SHA-256:   {result['sha256']}")
        print(f"Tables:    {result['verification']['table_count']}")
        if args.keep_last > 0:
            removed = prune_old_backups(args.dest_dir, args.keep_last)
            if removed:
                print(f"Pruned old backups: {', '.join(removed)}")
        return 0

    if args.command == "verify":
        result = verify_sqlite_integrity(args.path)
        print(f"Integrity OK: {result['ok']} | Tables: {result['table_count']} | FK issues: {result['foreign_key_violations']}")
        return 0 if result["ok"] else 1

    if args.command == "restore":
        result = restore_and_verify(args.backup, args.target, force=args.force)
        print(f"Restore OK: {result['restored_path']} (checksum_verified={result['checksum_verified']})")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
