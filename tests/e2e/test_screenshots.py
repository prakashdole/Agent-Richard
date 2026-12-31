"""Capture review screenshots into docs/screenshots/.

    RICHARD_SCREENSHOTS=1 uv run pytest tests/e2e/test_screenshots.py
    RICHARD_SCREENSHOTS=today,capabilities uv run pytest tests/e2e/test_screenshots.py   # just these

Only sample (fictional, labelled) data, the empty owner workspace and made-up pastes are
captured. Today is captured from its own fresh data directory for each theme, so earlier
pages cannot change its numbers.
"""

import os
import re

import pytest
from conftest import ROOT, use_sample
from test_round2 import LATEX_CHAT, chatgpt_export

OUT = ROOT / "docs" / "screenshots"
CHAT = (ROOT / "tests" / "fixtures" / "personal" / "sample_chat.txt").read_text()
WANTED = os.environ.get("RICHARD_SCREENSHOTS", "")
pytestmark = pytest.mark.skipif(not WANTED, reason="set RICHARD_SCREENSHOTS=1 to capture")


def shoot(page, name: str, width: int) -> None:
    """The whole page: grow the window so sticky and fixed bars sit where a reader sees them."""
    if WANTED != "1" and name not in WANTED.split(","):
        return
    page.wait_for_load_state("networkidle")
    page.evaluate("document.fonts.ready")
    height = max(900 if width > 800 else 844, page.evaluate("document.documentElement.scrollHeight"))
    page.set_viewport_size({"width": width, "height": min(height, 9000)})
    page.wait_for_timeout(250)
    page.screenshot(path=OUT / f"{name}-{width}.png")
    page.set_viewport_size({"width": width, "height": 900 if width > 800 else 844})


@pytest.mark.parametrize("width", [1440, 390])
def test_capture(server, open_page, tmp_path, width):
    OUT.mkdir(parents=True, exist_ok=True)
    touch = width < 800
    options = {
        "width": width,
        "height": 844 if touch else 900,
        "reduced_motion": "reduce",
        "has_touch": touch,
        "is_mobile": touch,
    }

    def fresh(name: str) -> None:
        server.stop()
        server.data_dir = tmp_path / name
        server.start()

    for name, scheme in [("today", "light"), ("today-night", "dark")]:
        fresh(name)
        page = open_page(**options, color_scheme=scheme)
        use_sample(page)
        page.goto("/")
        page.locator(".spread-ai [data-dev]").first.wait_for()
        shoot(page, name, width)

    fresh("rest")
    owner = open_page(**options)
    owner.goto("/")
    owner.get_by_role("heading", name="Nothing is recorded yet").wait_for()
    shoot(owner, "today-empty", width)
    owner.goto("/me/import")
    owner.get_by_label("Paste a conversation").wait_for()
    shoot(owner, "import", width)
    owner.get_by_label("Export file (.zip").set_input_files(
        {"name": "conversations.json", "mimeType": "application/json", "buffer": chatgpt_export(12)}
    )
    owner.get_by_role("button", name="Upload and list conversations").click()
    owner.locator("li.pick").first.wait_for()
    owner.get_by_role("checkbox", name="Select Export chat 11").check()
    shoot(owner, "import-index", width)
    owner.goto("/me/import")
    owner.get_by_label("Paste a conversation").fill(CHAT)
    owner.get_by_role("button", name="Preview").click()
    owner.get_by_role("heading", name="Review before saving").wait_for()
    shoot(owner, "import-preview", width)
    if touch:
        owner.goto("/me/import")  # a reload drops the previous preview
        owner.get_by_label("Paste a conversation").fill(LATEX_CHAT)
        owner.get_by_role("button", name="Preview").click()
        owner.get_by_role("button", name="Save 1 conversation").click()
        owner.wait_for_url(re.compile(r"/me/conversations/cnv_"))
        owner.locator(".turn p.pre").first.wait_for()
        shoot(owner, "equations", width)

    page = open_page(**options)
    use_sample(page)
    development = server.api("GET", "/intel/developments?limit=1", workspace="sample")["items"][0]["id"]
    for name, route in [
        ("ai-feed", "/ai"),
        ("ai-feed-new", "/ai?new_since_visit=1&sort=newest"),
        ("development", f"/ai/d/{development}"),
        ("me", "/me"),
        ("knowledge", "/me/knowledge"),
        ("experiments", "/me/experiments"),
        ("capabilities", "/ai/capabilities"),
        ("settings", "/settings"),
    ]:
        page.goto(route)
        page.get_by_role("heading", level=1).wait_for()
        shoot(page, name, width)
