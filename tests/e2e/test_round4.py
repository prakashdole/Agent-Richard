"""Days in the owner's timezone, role labels, and count links that open exactly what they count."""

import re

from conftest import use_sample
from playwright.sync_api import expect


def test_date_boxes_show_the_owners_day_and_keep_the_instant(server, page):
    # 20:30 UTC on the 30th is 02:00 on the 31st in India.
    address = "/ai?from=2026-12-30T20:30:00Z&to=2026-12-30T20:45:00Z"
    page.goto(address)  # a deep link: Today has not been opened
    expect(page.get_by_label("From", exact=True)).to_have_value("2026-12-31")
    expect(page.get_by_label("To", exact=True)).to_have_value("2026-12-31")
    assert page.url.endswith(address)

    server.api("PATCH", "/settings", {"timezone": "America/Los_Angeles"})
    page.reload()
    expect(page.get_by_label("From", exact=True)).to_have_value("2026-12-30")
    assert page.url.endswith(address)


def test_source_roles_are_written_with_a_capital(server, page):
    server.api(
        "POST",
        "/intel/capabilities",
        {
            "title": "[Test] Reads a torn receipt",
            "reproductions": [{"url": "https://example.org/r", "note": "disagreement: Could not repeat it"}],
        },
    )
    page.goto("/ai/capabilities")
    expect(page.get_by_role("link", name=re.compile("^Disagreement: Could not repeat it"))).to_be_visible()

    use_sample(page)
    developments = server.api("GET", "/intel/developments?limit=50", workspace="sample")["items"]
    several = next(d for d in developments if d["source_count"] > 2)
    page.goto(f"/ai/d/{several['id']}")
    history = page.get_by_role("region", name="History")
    expect(history.get_by_text(re.compile("Added: Replication from"))).to_be_visible()
    expect(history).not_to_contain_text("Added: replication")


def visit_at(server, moment: str) -> None:
    """Restart with an earlier clock and record a visit then."""
    server.extra_env = {"RICHARD_FAKE_NOW": moment}
    server.restart()
    server.api("POST", "/visit", {})


def open_each_count(page, since: dict) -> None:
    """Every masthead number equals the length of the list its link opens."""
    wanted = [
        ("development", since["count"], None),
        ("model", since["by_kind"].get("model_release", 0), "model_release"),
        ("paper", since["by_kind"].get("paper", 0), "paper"),
        ("price change", since["by_kind"].get("pricing", 0), "pricing"),
    ]
    for noun, count, kind in wanted:
        page.goto("/")
        counts = page.get_by_role("list", name="Since your last visit")
        counts.get_by_role("link", name=f"{count} {noun}{'' if count == 1 else 's'}").click()
        expect(page).to_have_url(re.compile(r"/ai\?new_since_visit=1"))
        if kind:
            expect(page).to_have_url(re.compile(f"kind={kind}&"))
        expect(page.get_by_text("New since your last visit").first).to_be_visible()
        expect(page.locator("[data-feed] article.entry")).to_have_count(count)


def test_later_visit_counts_equal_the_lists_they_open(server, page):
    def add(slug: str, kind: str) -> None:
        body = {"url": f"https://example.org/{slug}", "title": f"[Test] {slug}", "kind": kind}
        server.api("POST", "/intel/manual", body)

    server.extra_env = {"RICHARD_FAKE_NOW": "2026-12-30T03:00:00Z"}
    server.restart()
    add("seen-before", "paper")
    visit_at(server, "2026-12-30T04:30:00Z")  # a day before "now"
    server.extra_env = {}
    server.restart()
    add("new-paper", "paper")
    add("new-model", "model_release")
    add("new-price", "pricing")

    page.goto("/")
    expect(page.get_by_role("heading", level=1)).to_have_text("Since Wed 30 Dec, 10:00")
    since = server.api("GET", "/home")["since"]
    assert since["count"] == 3 and not since["first_visit"], since
    open_each_count(page, since)

    # The filter is named and can be taken off.
    page.goto("/ai?new_since_visit=1&sort=newest")
    expect(page.locator("[data-feed] article.entry")).to_have_count(3)
    expect(page.locator("[data-feed] .hl")).to_have_count(3)
    page.get_by_role("button", name="Remove filter: New since your last visit").click()
    expect(page).not_to_have_url(re.compile("new_since_visit"))
    expect(page.locator("[data-feed] article.entry")).to_have_count(4)
    expect(page.locator("[data-feed] .hl")).to_have_count(3)


def test_sample_counts_equal_their_lists_despite_backlog(server, page):
    """Old items Richard only just found make "new" differ from a plain date filter."""
    use_sample(page)
    page.goto("/")
    expect(page.get_by_role("list", name="Since your last visit")).to_be_visible()
    since = server.api("GET", "/home", workspace="sample")["since"]
    by_date = server.api("GET", f"/intel/developments?from={since['window_from']}", workspace="sample")
    assert by_date["total"] != since["count"], "the sample no longer has backlog to tell the two apart"
    open_each_count(page, since)


def test_a_page_left_open_overnight_still_knows_the_day(page):
    page.clock.install()
    page.goto("/")
    expect(page.get_by_role("heading", level=1)).to_have_text("Your first visit")
    page.clock.fast_forward("24:00:00")
    page.keyboard.press("n")  # re-renders the page under the sheet with its cached data
    expect(page.get_by_role("dialog", name="Capture").get_by_label("Day")).to_have_value("2027-01-01")
