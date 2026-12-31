"""First-visit counts, capability entries with gaps, and social sentiment."""

import re

from conftest import use_sample
from playwright.sync_api import expect


def add_link(server, slug: str, title: str, kind: str) -> None:
    server.api("POST", "/intel/manual", {"url": f"https://example.org/{slug}", "title": title, "kind": kind})


def test_first_visit_counts_match_the_feeds_they_open(server, page):
    # One development from well before Today's window, then two inside it.
    server.extra_env = {"RICHARD_FAKE_NOW": "2026-12-20T04:30:00Z"}
    server.restart()
    add_link(server, "old", "[Test] An older paper", "paper")
    server.extra_env = {}
    server.restart()
    add_link(server, "paper", "[Test] A fresh paper", "paper")
    add_link(server, "model", "[Test] A fresh model", "model_release")

    page.goto("/")
    expect(page.get_by_role("heading", level=1)).to_have_text("Your first visit")
    counts = page.get_by_role("list", name="In the last 3 days")
    expect(page.get_by_text("Counts since Mon 28 Dec, 10:00, the last 3 days.")).to_be_visible()
    # Pasted links are weakly sourced, so they sit in Watch; the column must not claim there are none.
    expect(page.get_by_text("What there is sits under Watch")).to_be_visible()
    expect(page.get_by_text("No developments today")).to_have_count(0)

    for link, total in [("2 developments", 2), ("1 paper", 1), ("1 model", 1)]:
        page.goto("/")
        counts.get_by_role("link", name=link).click()
        expect(page.locator("[data-feed] article.entry")).to_have_count(total)
        expect(page.get_by_text(re.compile(rf"^{total} developments?$"))).to_be_visible()

    # The server flags these as new, but there is no last visit, so nothing says or shows "new".
    assert all(
        d["is_new_since_visit"] for d in server.api("GET", "/intel/developments?new_since_visit=1")["items"]
    )
    named = page.get_by_role("button", name="Remove filter: Since Mon 28 Dec, 10:00")  # the filter's name
    expect(named).to_be_visible()
    for route in ["/ai?new_since_visit=1", "/ai", "/", "/ai/models"]:
        page.goto(route)
        page.wait_for_load_state("networkidle")
        expect(page.locator("main .hl"), route).to_have_count(0)
        expect(page.get_by_text("New since your last visit"), route).to_have_count(0)

    # A busy window is 36 hours, and the line follows the server, not a fixed number.
    for i in range(4):
        add_link(server, f"more-{i}", f"[Test] Another development {i}", "product")
    page.goto("/")
    expect(page.get_by_text("Counts since Tue 29 Dec, 22:00, the last 36 hours.")).to_be_visible()
    page.get_by_role("list", name="In the last 36 hours").get_by_role("link", name="6 developments").click()
    expect(page.locator("[data-feed] article.entry")).to_have_count(6)


def test_capability_shows_only_what_a_source_stated(server, page):
    server.api("POST", "/intel/capabilities", {"title": "[Test] Solves a named conjecture"})
    server.api(
        "POST",
        "/intel/capabilities",
        {
            "title": "[Test] Reads a torn receipt",
            "what_happened": "It reassembled a receipt from a photo.",
            "demo_url": "https://example.org/demo",
        },
    )
    page.goto("/ai/capabilities")
    bare = page.locator("li.entry").filter(has_text="Solves a named conjecture")
    expect(bare.locator("dt")).to_have_text(["Could earlier models do it?"])
    expect(bare.locator("dd")).to_have_text(["Unknown"])
    expect(bare).to_contain_text(
        "Not stated: what happened, model, who showed it, conditions, limitations, "
        "a link to the demonstration."
    )
    expect(bare.get_by_text("Original demonstration")).to_have_count(0)
    expect(bare.locator(".unknown")).to_have_count(0)

    told = page.locator("li.entry").filter(has_text="Reads a torn receipt")
    expect(told.locator("dt")).to_have_text(["What happened", "Could earlier models do it?"])
    expect(told).to_contain_text("Not stated: model, who showed it, conditions, limitations.")
    expect(told.get_by_role("link", name="Original demonstration")).to_be_visible()


def test_sentiment_shows_on_social_entries_in_feeds_only_when_known(page):
    use_sample(page)
    words = page.get_by_text("Sentiment (estimate): mixed")
    page.goto("/ai/social")  # the sample's one discussion is scored mixed
    expect(words).to_have_count(1)

    # Then set every value on the real response, to cover "unknown" and the other kinds.
    value = "unknown"

    def scored(route):
        response = route.fetch()
        data = response.json()
        for item in data["items"]:
            item["sentiment"] = value
        route.fulfill(response=response, json=data)

    page.route(re.compile(r"/api/v1/intel/developments\?"), scored)
    page.reload()
    expect(page.locator("[data-feed] article.entry").first).to_be_visible()
    expect(page.get_by_text("Sentiment (estimate)")).to_have_count(0)

    value = "mixed"
    page.goto("/ai?sort=newest")
    expect(page.locator("[data-feed] article.entry").nth(5)).to_be_visible()
    discussions = page.locator("[data-feed] .entry-meta").filter(has_text="Discussion")
    assert discussions.count() >= 1
    expect(words).to_have_count(discussions.count())
