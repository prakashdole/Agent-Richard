"""Environment configuration. Read on demand so tests and demos can change it."""

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def flag(name: str, default: bool = False) -> bool:
    value = env(name).lower()
    return default if not value else value in {"1", "true", "yes", "on"}


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal KEY=VALUE reader. Existing environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().removeprefix("export ")
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        if key.strip() and value:
            os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True)
class Config:
    data_dir: Path
    host: str
    port: int
    allow_remote: bool
    session_secret: str
    offline: bool
    background: bool

    @property
    def remote(self) -> bool:
        return self.host not in LOOPBACK


def load() -> Config:
    try:
        port = int(env("RICHARD_PORT", "8787"))
    except ValueError:
        raise SystemExit("RICHARD_PORT must be a number.") from None
    return Config(
        data_dir=Path(env("RICHARD_DATA_DIR") or "~/.richard/v2").expanduser(),
        host=env("RICHARD_HOST", "127.0.0.1") or "127.0.0.1",
        port=port,
        allow_remote=flag("RICHARD_ALLOW_REMOTE"),
        session_secret=env("RICHARD_SESSION_SECRET"),
        offline=flag("RICHARD_OFFLINE"),
        background=flag("RICHARD_BACKGROUND", True),
    )
