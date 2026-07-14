"""
Backup and restore commands for GroundRAG Admin.

Covers:
  - SQLite database (online backup via sqlite3 .backup)
  - Source documents (data/docs/)
  - FAISS indexes (data/vector_index/)
  - Cache and traces (optional)

Usage:
  python -m app.commands.backup backup   # creates timestamped backup
  python -m app.commands.backup restore /path/to/backup   # restores from backup
"""

import argparse
import shutil
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

from app.settings import settings


BACKUP_DIR = Path(settings.BASE_DIR) / "data" / "backups"
DOCS_DIR = Path(settings.BASE_DIR) / "data" / "docs"
INDEX_DIR = Path(settings.BASE_DIR) / "data" / "vector_index"
CACHE_DIR = Path(settings.BASE_DIR) / "data" / "cache"
TRACES_DIR = Path(settings.BASE_DIR) / "data" / "traces"


def _timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def backup() -> Path:
    """Create a timestamped backup of all persistent data."""
    ts = _timestamp()
    target = BACKUP_DIR / ts
    target.mkdir(parents=True, exist_ok=True)

    db_path = settings.DATABASE_PATH
    if db_path.exists():
        _backup_sqlite(db_path, target / "db.sqlite3")
        print(f"  SQLite: {db_path} -> {target / 'db.sqlite3'}")

    for name, src in [("documents", DOCS_DIR), ("indexes", INDEX_DIR),
                       ("cache", CACHE_DIR), ("traces", TRACES_DIR)]:
        if src.exists():
            dest = target / name
            shutil.copytree(src, dest, dirs_exist_ok=True)
            print(f"  {name}: {src} -> {dest}")

    print(f"\nBackup created: {target}")
    return target


def _backup_sqlite(source: Path, dest: Path) -> None:
    """Use SQLite's online backup API for safe database copy."""
    src_conn = sqlite3.connect(str(source))
    dst_conn = sqlite3.connect(str(dest))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()


def restore(backup_path: Path) -> None:
    """Restore persistent data from a backup directory."""
    if not backup_path.exists():
        print(f"Backup not found: {backup_path}", file=sys.stderr)
        sys.exit(1)

    db_path = settings.DATABASE_PATH
    backup_db = backup_path / "db.sqlite3"
    if backup_db.exists():
        db_path.parent.mkdir(parents=True, exist_ok=True)
        _restore_sqlite(backup_db, db_path)
        print(f"  SQLite: {backup_db} -> {db_path}")

    for name, dest in [("documents", DOCS_DIR), ("indexes", INDEX_DIR),
                        ("cache", CACHE_DIR), ("traces", TRACES_DIR)]:
        src = backup_path / name
        if src.exists():
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(src, dest)
            print(f"  {name}: {src} -> {dest}")

    print(f"\nRestore complete from: {backup_path}")


def _restore_sqlite(source: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)


def list_backups() -> list[Path]:
    """List available backups, most recent first."""
    if not BACKUP_DIR.exists():
        return []
    return sorted(BACKUP_DIR.iterdir(), key=lambda p: p.name, reverse=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="GroundRAG Admin backup/restore")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("backup", help="Create a timestamped backup")
    restore_parser = sub.add_parser("restore", help="Restore from a backup")
    restore_parser.add_argument("path", type=Path, help="Path to backup directory")
    sub.add_parser("list", help="List available backups")

    args = parser.parse_args()

    if args.command == "backup":
        backup()
    elif args.command == "restore":
        restore(args.path)
    elif args.command == "list":
        backups = list_backups()
        if not backups:
            print("No backups found.")
        for b in backups:
            size = sum(f.stat().st_size for f in b.rglob("*") if f.is_file())
            print(f"  {b.name}  ({_format_size(size)})")


def _format_size(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


if __name__ == "__main__":
    main()
