"""The Richard app: local-only guard, one error shape, idempotency, routers and the SPA."""

import asyncio
import base64
import hmac
import json
import logging
import re
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from server import clock, config, db, errors, jobs
from server.deps import CONNS
from server.routes import intel, personal, system

VERSION = "2.0.0"
DIST = config.ROOT / "dist"
API = "/api/v1"
logger = logging.getLogger("richard")

LOCAL_HOST = re.compile(r"(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?")
LOCAL_ORIGIN = re.compile(r"https?://(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?")
MAX_BODY = 10 * 1024 * 1024
MAX_RESTORE_BODY = 96 * 1024 * 1024
MAX_STORED_RESPONSE = 512 * 1024
KEEP_KEYS = timedelta(hours=24)
IMPORTS = f"{API}/imports/"
# The one body the guard does not read: full export files, streamed to disk by their handler,
# which enforces its own 512 MiB cap.
UPLOAD_PATH = f"{IMPORTS}upload"
SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "content-security-policy": (
        "default-src 'self'; font-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; "
        "base-uri 'none'; form-action 'self'"
    ),
    "referrer-policy": "no-referrer",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
    "cross-origin-opener-policy": "same-origin",
}


def blocked_reason(headers: dict[str, str], path: str, settings: config.Config) -> str | None:
    """Why a request is refused, or None. Remote mode swaps the host rule for a password."""
    host = headers.get("host", "")
    remote = settings.allow_remote and settings.session_secret and settings.remote
    if not remote and not LOCAL_HOST.fullmatch(host):
        return "Open Richard directly on localhost."
    origin = headers.get("origin", "")
    fetch_site = headers.get("sec-fetch-site", "")
    if fetch_site == "cross-site":
        return "Cross-site requests are not allowed."
    # A dev proxy rewrites Host; the browser's own same-origin statement still holds then.
    proxied = fetch_site == "same-origin" and LOCAL_ORIGIN.fullmatch(origin)
    if origin and origin not in (f"http://{host}", f"https://{host}") and not proxied:
        return "Cross-origin requests are not allowed."
    if (path == "/api" or path.startswith("/api/")) and headers.get("x-richard") != "1":
        return "API requests need the X-Richard header."
    return None


def never_stored(path: str) -> bool:
    """Responses holding pasted text or whole archives are never kept for replay."""
    if path == f"{API}/export":
        return True
    if not path.startswith(IMPORTS):
        return False
    rest = path.removeprefix(IMPORTS)
    return rest in ("preview", "upload") or rest.startswith("index/") or rest.endswith("/analyse-external")


def _password_ok(headers: dict[str, str], secret: str) -> bool:
    value = headers.get("authorization", "")
    if not value.startswith("Basic "):
        return False
    try:
        _, _, password = base64.b64decode(value[6:], validate=True).decode().partition(":")
    except (ValueError, UnicodeDecodeError):
        return False
    return hmac.compare_digest(password.encode(), secret.encode())


class Guard:
    """Outermost checks, committed writes before the response, idempotent POSTs, headers."""

    def __init__(self, app: ASGIApp):
        self.app = app
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        path, method = scope["path"], scope["method"]
        request_id = scope["richard.request_id"] = uuid4().hex
        settings = config.load()
        is_api = path.startswith("/api/")
        started = False

        async def reply(status: int, message: str, extra: dict[str, str] | None = None, **kwargs) -> None:
            response = JSONResponse(
                errors.body(status, message, request_id=request_id, **kwargs),
                status_code=status,
                headers={**SECURITY_HEADERS, "cache-control": "no-store", **(extra or {})},
            )
            await response(scope, receive, send)

        remote = settings.allow_remote and settings.session_secret and settings.remote
        if remote and not _password_ok(headers, settings.session_secret):
            return await reply(
                403, "Sign in with the session secret.", {"www-authenticate": 'Basic realm="Richard"'}
            )
        reason = blocked_reason(headers, path, settings)
        if reason:
            return await reply(403, reason, code="local_only")

        async def send_wrapper(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                await run_in_threadpool(self._settle, scope, message["status"] < 400)
                extra = [(k.encode(), v.encode()) for k, v in SECURITY_HEADERS.items()]
                if is_api:
                    extra.append((b"cache-control", b"no-store"))
                elif path.startswith("/assets/") and message["status"] == 200:
                    extra.append((b"cache-control", b"public, max-age=31536000, immutable"))
                else:
                    extra.append((b"cache-control", b"no-cache"))
                extra.append((b"x-request-id", request_id.encode()))
                message = {**message, "headers": [*message.get("headers", []), *extra]}
                started = True
            await send(message)

        try:
            streamed = method == "POST" and path == UPLOAD_PATH
            if method in ("POST", "PATCH", "PUT", "DELETE") and not streamed:
                limit = MAX_RESTORE_BODY if path == f"{API}/restore" else MAX_BODY
                body = await self._read_body(receive, headers, limit)
                if body is None:
                    return await reply(413, "The upload is too large. Choose a smaller selection.")
                receive = self._replay(body, receive)
                key = headers.get("idempotency-key", "").strip()
                if method == "POST" and is_api and key and not never_stored(path):
                    if len(key) > 200:
                        return await reply(422, "The Idempotency-Key is too long.")
                    return await self._idempotent(
                        scope, receive, send_wrapper, reply, headers, key, f"{method} {path}"
                    )
            await self.app(scope, receive, send_wrapper)
        except Exception as error:  # noqa: BLE001 — log the class only: messages may hold private text
            logger.error("Request %s failed: %s", request_id, type(error).__name__)
            self._settle(scope, False)
            if not started:
                busy = "locked" in str(error).lower() and "sqlite" in type(error).__module__
                await reply(
                    503 if busy else 500,
                    "Richard is busy writing. Try again." if busy else "The request failed on this computer.",
                    retryable=True,
                )

    @staticmethod
    def _settle(scope: Scope, commit: bool) -> None:
        for conn in scope.get(CONNS, []):
            try:
                if commit:
                    conn.commit()
                else:
                    conn.rollback()
            except Exception:
                if commit:
                    raise

    @staticmethod
    async def _read_body(receive: Receive, headers: dict[str, str], limit: int) -> bytes | None:
        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            return None
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                break
            body.extend(message.get("body", b""))
            if len(body) > limit:
                return None
            if not message.get("more_body"):
                break
        return bytes(body)

    @staticmethod
    def _replay(body: bytes, receive: Receive) -> Receive:
        sent = False

        async def replay() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        return replay

    async def _idempotent(self, scope, receive, send, reply, headers, key, route) -> None:
        workspace = headers.get("x-richard-workspace", "owner").strip().lower() or "owner"
        if workspace not in db.WORKSPACES:
            return await self.app(scope, receive, send)
        lock = self._locks.setdefault((workspace, key), asyncio.Lock())
        try:
            async with lock:
                stored = await run_in_threadpool(_stored_response, workspace, key)
                if stored:
                    if stored["route"] != route:
                        return await reply(409, "This request key was already used for another action.")
                    response = JSONResponse(json.loads(stored["response_json"]), status_code=stored["status"])
                    response.headers["idempotent-replay"] = "true"
                    return await response(scope, receive, send)
                captured: dict = {"status": 500, "body": bytearray()}

                async def capture(message: Message) -> None:
                    if message["type"] == "http.response.start":
                        captured["status"] = message["status"]
                    elif message["type"] == "http.response.body":
                        captured["body"].extend(message.get("body", b""))
                        if not message.get("more_body"):
                            await run_in_threadpool(_store_response, workspace, key, route, captured)
                    await send(message)

                await self.app(scope, receive, capture)
        finally:
            if not lock.locked():
                self._locks.pop((workspace, key), None)


def _stored_response(workspace: str, key: str) -> dict | None:
    conn = db.connect(workspace)
    try:
        row = conn.execute(
            "SELECT route, status, response_json FROM idempotency WHERE key=? AND created_at >= ?",
            (key, clock.iso(clock.now() - KEEP_KEYS)),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def _store_response(workspace: str, key: str, route: str, captured: dict) -> None:
    if captured["status"] >= 500 or len(captured["body"]) > MAX_STORED_RESPONSE:
        return
    try:
        text = bytes(captured["body"]).decode() or "null"
        json.loads(text)
    except (UnicodeDecodeError, ValueError):
        return
    conn = db.connect(workspace)
    try:
        now = clock.now_iso()
        conn.execute("DELETE FROM idempotency WHERE created_at < ?", (clock.iso(clock.now() - KEEP_KEYS),))
        conn.execute(
            "INSERT OR REPLACE INTO idempotency(key, route, status, response_json, created_at) "
            "VALUES (?,?,?,?,?)",
            (key, route, captured["status"], text, now),
        )
        conn.commit()
    finally:
        conn.close()


def _start_background() -> jobs.Runner:
    from server.intel import tasks

    tasks.register_handlers()
    runner = jobs.Runner(tick=tasks.tick if config.load().background else None)
    runner.start()
    return runner


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.initialise("owner")
    runner = _start_background()
    try:
        yield
    finally:
        runner.stop()


def create_app(dist: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="Richard",
        version=VERSION,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=f"{API}/openapi.json",
        responses={
            status: {"model": errors.ErrorBody} for status in (400, 403, 404, 409, 413, 422, 500, 503)
        },
    )
    site_root = (dist or DIST).resolve()

    def failure(request: Request, status: int, message: str, **kwargs) -> JSONResponse:
        request_id = request.scope.get("richard.request_id")
        return JSONResponse(errors.body(status, message, request_id=request_id, **kwargs), status_code=status)

    @app.exception_handler(errors.ApiError)
    async def api_error(request: Request, error: errors.ApiError):
        return failure(
            request,
            error.status,
            error.message,
            code=error.code,
            retryable=error.retryable,
            fields=error.fields,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError):
        fields = {}
        for problem in error.errors()[:20]:
            name = ".".join(str(part) for part in problem.get("loc", ())[1:]) or "body"
            fields[name] = str(problem.get("msg", "Invalid value"))[:200]
        return failure(request, 422, "Check the input and try again.", fields=fields)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        detail = error.detail if isinstance(error.detail, str) else "The request failed."
        return failure(request, error.status_code, detail)

    for router in (system.router, intel.router, personal.router):
        app.include_router(router, prefix=API)

    @app.get("/{asset:path}", include_in_schema=False)
    def site(asset: str, request: Request):
        if asset == "api" or asset.startswith("api/"):
            return failure(request, 404, "No such API endpoint.")
        index = site_root / "index.html"
        if not index.is_file():
            return failure(request, 404, "Build the web app with npm run build first.")
        try:
            path = (site_root / asset).resolve() if asset else index
            inside = path.is_relative_to(site_root)
            found = inside and path.is_file()
        except (OSError, ValueError):
            return failure(request, 404, "No such file.")
        if found:
            return FileResponse(path)
        if not inside or "." in asset.rsplit("/", 1)[-1] or asset.startswith("assets/"):
            return failure(request, 404, "No such file.")
        return FileResponse(index)

    app.add_middleware(Guard)
    return app


app = create_app()
