"""`uv run python -m server` starts Richard. `--openapi` prints the API schema and exits."""

import json
import logging
import sys

import uvicorn

from server import config


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    config.load_dotenv()
    settings = config.load()
    if "--openapi" in args:
        from server.app import app

        print(json.dumps(app.openapi(), indent=1))
        return
    if settings.remote and not (settings.allow_remote and len(settings.session_secret) >= 16):
        raise SystemExit(
            f"Refusing to listen on {settings.host}. Richard is private: use 127.0.0.1, or set "
            "RICHARD_ALLOW_REMOTE=1 and a RICHARD_SESSION_SECRET of at least 16 characters."
        )
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx logs full URLs at INFO; Richard logs categories only.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    print(f"Richard: http://{settings.host}:{settings.port}  (data: {settings.data_dir})", flush=True)
    uvicorn.run(
        "server.app:app",
        host=settings.host,
        port=settings.port,
        access_log=False,
        server_header=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
