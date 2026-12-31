"""axe on the main routes at phone and desktop widths, both themes. Serious problems fail."""

import pytest
from axe_playwright_python.sync_playwright import Axe
from conftest import use_sample

ROUTES = [
    "/",
    "/me",
    "/me/activity",
    "/me/import",
    "/me/knowledge",
    "/me/knowledge/speculative-decoding",
    "/me/experiments",
    "/me/library",
    "/ai",
    "/ai/models",
    "/ai/benchmarks",
    "/ai/pricing",
    "/settings",
]


def serious(page, label: str) -> list[str]:
    result = Axe().run(page)
    return [
        f"{label}: {v['id']} ({v['impact']}) {[n['target'] for n in v['nodes']][:3]}"
        for v in result.response["violations"]
        if v["impact"] in ("serious", "critical")
    ]


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [390, 1440])
def test_axe(server, open_page, width, scheme):
    page = open_page(width=width, color_scheme=scheme, reduced_motion="reduce", bypass_csp=True)
    use_sample(page)
    detail = server.api("GET", "/intel/developments?limit=1", workspace="sample")["items"][0]["id"]
    problems: list[str] = []
    for route in [*ROUTES, f"/ai/d/{detail}"]:
        page.goto(route)
        page.wait_for_load_state("networkidle")
        page.get_by_role("heading", level=1).wait_for()
        problems += serious(page, route)
    page.goto("/")
    page.wait_for_load_state("networkidle")
    page.keyboard.press("ControlOrMeta+k")
    problems += serious(page, "palette")
    page.keyboard.press("Escape")
    page.keyboard.press("n")
    problems += serious(page, "capture")
    assert not problems, "\n".join(problems)
