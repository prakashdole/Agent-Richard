"""Browser tests: the real server on a free port with a temporary data dir, offline, frozen clock.

Run `npm run build` first; the server serves `dist/`.
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
# The browser suite freezes its own clock: Thursday 31 December, 10:00 in Asia/Kolkata.
FAKE_NOW = "2026-12-31T04:30:00Z"
expect.set_options(timeout=7_000)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server:
    def __init__(self, data_dir: Path, log: Path):
        self.data_dir = data_dir
        self.log = log
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.process: subprocess.Popen | None = None
        self.extra_env: dict[str, str] = {}

    def start(self) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("RICHARD_", "FIREWORKS_"))}
        env |= {
            "RICHARD_DATA_DIR": str(self.data_dir),
            "RICHARD_PORT": str(self.port),
            "RICHARD_OFFLINE": "1",
            "RICHARD_BACKGROUND": "0",
            "RICHARD_FAKE_NOW": FAKE_NOW,
            **self.extra_env,
        }
        with self.log.open("ab") as out:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "server"], cwd=ROOT, env=env, stdout=out, stderr=out
            )
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                self.api("GET", "/health")
                return
            except (urllib.error.URLError, ConnectionError):
                if self.process.poll() is not None:
                    break
                time.sleep(0.1)
        raise RuntimeError(f"Server did not start:\n{self.log.read_text()[-3000:]}")

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def restart(self) -> None:
        self.stop()
        self.start()

    def api(self, method: str, path: str, body: object = None, workspace: str = "owner"):
        request = urllib.request.Request(
            f"{self.url}/api/v1{path}",
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"X-Richard": "1", "X-Richard-Workspace": workspace, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            text = response.read()
        return json.loads(text) if text else None


@pytest.fixture(scope="session", autouse=True)
def built_app():
    if not (ROOT / "dist" / "index.html").is_file():
        pytest.fail("dist/ is missing. Run `npm run build` before the browser tests.")


@pytest.fixture
def server(tmp_path):
    instance = Server(tmp_path / "data", tmp_path / "server.log")
    instance.start()
    yield instance
    instance.stop()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        yield chromium
        chromium.close()


@pytest.fixture
def open_page(browser, server):
    """Make a page. Any uncaught script error fails the test."""
    contexts = []
    errors: list[str] = []

    def make(width: int = 1440, height: int = 900, **options):
        context = browser.new_context(
            base_url=server.url, viewport={"width": width, "height": height}, **options
        )
        contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        return page

    yield make
    for context in contexts:
        context.close()
    assert not errors, f"Uncaught page errors: {errors}"


@pytest.fixture
def page(open_page):
    return open_page()


def use_sample(page) -> None:
    page.add_init_script("localStorage.setItem('richard.workspace', 'sample')")


def no_sideways_scroll(page) -> None:
    wide, view = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    assert wide <= view, f"Page scrolls sideways: {wide}px in a {view}px window"
