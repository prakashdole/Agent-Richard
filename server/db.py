"""One SQLite file per workspace, numbered SQL migrations, private file modes."""

import logging
import os
import sqlite3
import threading
from pathlib import Path

from server import clock, config

MIGRATIONS = Path(__file__).with_name("migrations")
WORKSPACES = ("owner", "sample")
logger = logging.getLogger(__name__)
_lock = threading.RLock()
_ready: set[str] = set()


def path_for(workspace: str = "owner") -> Path:
    if workspace not in WORKSPACES:
        raise ValueError("Unknown workspace")
    directory = config.load().data_dir
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return directory / f"{workspace}.db"


def open_path(path: Path) -> sqlite3.Connection:
    """Open (creating with mode 0600) without running migrations."""
    if not path.exists():
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA secure_delete=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def migrate(conn: sqlite3.Connection, directory: Path = MIGRATIONS) -> list[str]:
    """Apply pending NNNN_name.sql files in lexical order, each in one transaction."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    conn.commit()
    done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    applied = []
    for file in sorted(directory.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        if file.stem in done:
            continue
        script = file.read_text(encoding="utf-8")
        try:
            conn.executescript(
                f"BEGIN IMMEDIATE;\n{script}\n;\n"
                f"INSERT INTO schema_migrations VALUES ('{file.stem}', '{clock.now_iso()}');\nCOMMIT;"
            )
        except sqlite3.Error:
            conn.rollback()
            logger.error("Migration failed: %s", file.name)
            raise
        applied.append(file.stem)
    return applied


def initialise(workspace: str) -> None:
    """Migrate and bootstrap a workspace once per process."""
    path = path_for(workspace)
    with _lock:
        if str(path) in _ready and path.exists():
            return
        conn = open_path(path)
        try:
            migrate(conn)
            from server.intel import bootstrap

            bootstrap.run(conn, workspace)
            conn.commit()
        finally:
            conn.close()
        for suffix in ("", "-wal", "-shm"):
            extra = path.with_name(path.name + suffix)
            if extra.exists():
                extra.chmod(0o600)
        _ready.add(str(path))


def connect(workspace: str = "owner") -> sqlite3.Connection:
    initialise(workspace)
    return open_path(path_for(workspace))


def workspace_name(conn: sqlite3.Connection) -> str:
    for row in conn.execute("PRAGMA database_list"):
        if row[1] == "main":
            return "sample" if Path(row[2] or "").stem == "sample" else "owner"
    return "owner"


def reset_cache() -> None:
    """Tests and delete-all use this so the next connection re-bootstraps."""
    with _lock:
        _ready.clear()
