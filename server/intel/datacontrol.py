"""Export, encrypted backup, restore and scoped deletion (SPEC §4).

Exports hold the owner's records and settings. They never hold secrets (those live only in
environment variables) or caches (idempotency keys, jobs, unconfirmed import previews).
"""

import json
import os
import sqlite3
import zlib
from base64 import b64decode, b64encode

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from server import clock, db, search
from server.errors import ApiError
from server.intel import bootstrap

FORMAT_VERSION = 1
AAD = b"richard-archive-1"
MAX_PLAIN_BYTES = 512 * 1024 * 1024
CACHES = {"idempotency", "jobs", "schema_migrations", "search_map"}
# Import staging tables hold raw, unconfirmed text: never exported, emptied by a restore.
CACHE_PREFIX = "import_"
INTEL_TABLES = (
    "claims", "development_versions", "development_keys", "development_items", "developments",
    "capabilities", "papers", "technology_signals", "technologies", "benchmark_results", "models",
    "repo_snapshots", "releases", "repos", "prices", "items", "watchlists", "alerts",
)  # fmt: skip
INTEL_ENTITIES = (
    "development", "model", "paper", "capability", "technology", "repo", "release", "company",
    "benchmark", "watchlist", "source", "price",
)  # fmt: skip


def data_tables(conn: sqlite3.Connection) -> list[str]:
    names = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    return [n for n in names if n not in CACHES and not n.startswith(("search_index", CACHE_PREFIX))]


def export(conn: sqlite3.Connection) -> dict:
    tables = {
        name: [dict(row) for row in conn.execute(f'SELECT * FROM "{name}"')] for name in data_tables(conn)
    }
    # The search index is derived, but carrying it makes a restore exact for both halves of Richard.
    tables["search_entries"] = [
        dict(row)
        for row in conn.execute(
            "SELECT entity_type, entity_id, title, body, tags, day, route FROM search_index"
        )
    ]
    return {
        "format": "richard-export",
        "version": FORMAT_VERSION,
        "exported_at": clock.now_iso(),
        "workspace": db.workspace_name(conn),
        "tables": tables,
    }


def _key(passphrase: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(passphrase.encode())


def encrypt(conn: sqlite3.Connection, passphrase: str) -> dict:
    salt, nonce = os.urandom(16), os.urandom(12)
    plain = zlib.compress(json.dumps(export(conn), ensure_ascii=False, separators=(",", ":")).encode())
    sealed = AESGCM(_key(passphrase, salt)).encrypt(nonce, plain, AAD)
    return {
        "format": "richard-archive",
        "version": FORMAT_VERSION,
        "salt": b64encode(salt).decode(),
        "nonce": b64encode(nonce).decode(),
        "body": b64encode(sealed).decode(),
    }


def _open(archive: dict, passphrase: str) -> dict:
    failure = ApiError(
        422, "invalid", "Check the backup file and passphrase. Nothing was changed.",
        fields={"passphrase": "The file could not be opened with this passphrase."},
    )  # fmt: skip
    try:
        if archive["version"] != FORMAT_VERSION:
            raise ApiError(422, "invalid", "This backup was made by a different version of Richard.")
        salt = b64decode(archive["salt"], validate=True)
        nonce = b64decode(archive["nonce"], validate=True)
        if len(salt) != 16 or len(nonce) != 12:
            raise failure
        sealed = b64decode(archive["body"], validate=True)
        plain = AESGCM(_key(passphrase, salt)).decrypt(nonce, sealed, AAD)
        inflater = zlib.decompressobj()
        text = inflater.decompress(plain, MAX_PLAIN_BYTES)
        if inflater.unconsumed_tail:
            raise ApiError(413, "too_large", "The backup is larger than Richard can restore.")
        document = json.loads(text)
        if document["format"] != "richard-export" or not isinstance(document["tables"], dict):
            raise failure
        return document
    except (InvalidTag, KeyError, TypeError, ValueError, zlib.error):
        raise failure from None


def restore(conn: sqlite3.Connection, archive: dict, passphrase: str, confirm: str) -> dict[str, int]:
    """Replace this workspace with the backup, in one transaction.

    The spending ledger is merged, never rolled back, and external processing comes back off.
    """
    if confirm != "RESTORE":
        raise ApiError(422, "invalid", "Type RESTORE to confirm.", fields={"confirm": "Type RESTORE."})
    document = _open(archive, passphrase)
    known = set(data_tables(conn))
    tables = document["tables"]
    unknown = set(tables) - known - {"search_entries"}
    if unknown:
        raise ApiError(422, "invalid", "The backup holds data this version of Richard does not understand.")
    columns = {name: {r[1] for r in conn.execute(f'PRAGMA table_info("{name}")')} for name in known}
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("PRAGMA defer_foreign_keys=ON")
    affected: dict[str, int] = {}
    try:
        conn.execute("UPDATE jobs SET state='cancelled', updated_at=? WHERE state IN ('queued','running','retryable')",
                     (clock.now_iso(),))  # fmt: skip
        for name in known - {"usage_ledger"}:
            conn.execute(f'DELETE FROM "{name}"')
        conn.execute("DELETE FROM search_index")
        conn.execute("DELETE FROM search_map")
        for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'import\\_%' ESCAPE '\\'"
        ).fetchall():
            conn.execute(f'DELETE FROM "{name}"')
        for name in sorted(tables):
            if name == "search_entries":
                continue
            count = 0
            for row in tables[name]:
                if not isinstance(row, dict) or not row or set(row) - columns[name]:
                    raise ApiError(422, "invalid", f"The backup's {name} table is not valid.")
                if any(not isinstance(v, str | int | float | type(None)) for v in row.values()):
                    raise ApiError(422, "invalid", f"The backup's {name} table is not valid.")
                verb = "INSERT OR IGNORE" if name == "usage_ledger" else "INSERT"
                quoted = ",".join(f'"{k}"' for k in row)
                conn.execute(
                    f'{verb} INTO "{name}" ({quoted}) VALUES ({",".join("?" * len(row))})', list(row.values())
                )
                count += 1
            affected[name] = count
        for entry in tables.get("search_entries", []):
            search.upsert(conn, **{k: entry.get(k) for k in (
                "entity_type", "entity_id", "title", "body", "tags", "day", "route")})  # fmt: skip
        conn.execute("DELETE FROM settings WHERE key='external_processing'")
        bootstrap.seed_definitions(conn)
        _recompute_personal(conn)
        conn.commit()
    except (sqlite3.Error, TypeError, AttributeError):
        conn.rollback()
        raise ApiError(422, "invalid", "The backup could not be restored. Nothing was changed.") from None
    except ApiError:
        conn.rollback()
        raise
    return {k: v for k, v in affected.items() if v}


def _recompute_personal(conn: sqlite3.Connection) -> None:
    from server.personal.erase import recompute

    recompute(conn)


def _wipe(conn: sqlite3.Connection, table: str, where: str, params: tuple, affected: dict) -> None:
    count = conn.execute(f'DELETE FROM "{table}" {where}', params).rowcount
    if count:
        affected[table] = affected.get(table, 0) + count


def _forget_search(conn: sqlite3.Connection, types: tuple[str, ...] | None) -> None:
    if types is None:
        conn.execute("DELETE FROM search_index")
        conn.execute("DELETE FROM search_map")
    else:
        marks = ",".join("?" * len(types))
        for row in conn.execute(
            f"SELECT entity_type, entity_id FROM search_map WHERE entity_type IN ({marks})", types
        ).fetchall():
            search.delete(conn, row[0], row[1])
    # Merge the index so deleted words do not linger in its segments.
    conn.execute("INSERT INTO search_index(search_index) VALUES ('optimize')")


def _erase_intel(conn: sqlite3.Connection, affected: dict) -> None:
    for table in INTEL_TABLES:
        _wipe(conn, table, "", (), affected)
    marks = ",".join("?" * len(INTEL_ENTITIES))
    for table in ("marks", "notes"):
        _wipe(conn, table, f"WHERE entity_type IN ({marks})", INTEL_ENTITIES, affected)
    _wipe(conn, "companies", "WHERE builtin=0", (), affected)
    conn.execute(
        "UPDATE sources SET etag=NULL, failures=0, last_attempt_at=NULL, last_success_at=NULL, "
        "next_attempt_at=NULL, last_error_code=NULL, last_error_message=NULL, item_count=0"
    )
    conn.execute("DELETE FROM app_state WHERE key LIKE 'requests:%' OR key='watchlist_seeded'")
    conn.execute("DELETE FROM jobs WHERE state != 'running'")


def delete(conn: sqlite3.Connection, scope: str, confirm: str) -> dict[str, int]:
    """Delete one scope and return the number of rows removed per table."""
    if confirm != "DELETE":
        raise ApiError(422, "invalid", "Type DELETE to confirm.", fields={"confirm": "Type DELETE."})
    affected: dict[str, int] = {}
    if scope == "intel":
        _erase_intel(conn, affected)
        _forget_search(conn, INTEL_ENTITIES)
        bootstrap.seed_definitions(conn)
    elif scope == "all":
        _erase_personal(conn, "personal", affected)
        _erase_intel(conn, affected)
        for table in ("marks", "notes", "settings"):
            _wipe(conn, table, "", (), affected)
        _wipe(conn, "app_state", "WHERE key != 'sample_seeded'", (), affected)
        _forget_search(conn, None)
        conn.execute("UPDATE sources SET muted=0, config_json=json_remove(config_json, '$.owner_interval')")
        bootstrap.seed_definitions(conn)
    else:
        _erase_personal(conn, scope, affected)
    # Stored replay responses can quote what was just deleted.
    conn.execute("DELETE FROM idempotency")
    conn.execute("INSERT INTO search_index(search_index) VALUES ('optimize')")
    return affected


def _erase_personal(conn: sqlite3.Connection, scope: str, affected: dict) -> None:
    from server.personal.erase import erase

    for table, count in erase(conn, scope).items():
        affected[table] = affected.get(table, 0) + count
