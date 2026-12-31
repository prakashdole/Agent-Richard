"""Acceptance flows from docs/briefs/A-web.md §5, against the real server."""

import re
import time

import pytest
from conftest import ROOT, no_sideways_scroll, use_sample
from playwright.sync_api import expect

CHAT = (ROOT / "tests" / "fixtures" / "personal" / "sample_chat.txt").read_text()
FAKE_KEY = "sk-proj-FAKEfake"


def import_chat(server, workspace: str = "owner") -> str:
    preview = server.api("POST", "/imports/preview", {"text": CHAT}, workspace)
    result = server.api(
        "POST",
        "/imports/confirm",
        {
            "preview_id": preview["preview_id"],
            "conversations": [
                {
                    "temp_id": c["temp_id"],
                    "redactions": {"accept": [r["id"] for r in c["redactions"]]},
                }
                for c in preview["conversations"]
            ],
        },
        workspace,
    )
    return result["created"][0]


def developments(server, workspace: str = "sample", **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return server.api("GET", f"/intel/developments?{query}", workspace=workspace)["items"]


def test_empty_owner_workspace_is_truthful_and_fast(page):
    started = time.monotonic()
    page.goto("/")
    expect(page.get_by_role("heading", level=1)).to_have_text("Your first visit", timeout=2000)
    assert time.monotonic() - started < 3, "Today took too long to become useful"
    expect(page.get_by_role("heading", name="Nothing is recorded yet")).to_be_visible()
    expect(page.get_by_text("never refreshed")).to_be_visible()
    expect(page.locator("[data-dev]")).to_have_count(0)
    expect(page.locator("input[type=password]")).to_have_count(0)
    expect(page.get_by_text("Sample workspace.", exact=True)).to_have_count(0)


def test_sample_workspace_is_labelled_and_separate(server, page):
    page.goto("/settings")
    page.get_by_role("button", name="Open the sample workspace").click()
    expect(page.get_by_text("Sample workspace.", exact=True)).to_be_visible()
    page.get_by_role("navigation", name="Primary", exact=True).get_by_role("link", name="Today").click()
    expect(page.locator(".spread-ai [data-dev]").first).to_be_visible()
    expect(page.locator("#in-work ~ *, .spread-me li").first).to_be_visible()
    page.get_by_role("button", name="Back to my workspace").click()
    expect(page.get_by_text("Sample workspace.", exact=True)).to_have_count(0)
    expect(page.locator("[data-dev]")).to_have_count(0)
    assert server.api("GET", "/activities")["total"] == 0
    assert server.api("GET", "/conversations")["total"] == 0


def test_logged_activity_shows_on_today_and_survives_restart(server, page):
    page.goto("/")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    page.keyboard.press("n")
    sheet = page.get_by_role("dialog", name="Capture")
    sheet.get_by_label("What did you do?").fill("Benchmarked vLLM with a draft model")
    sheet.get_by_label("Minutes (optional)").fill("45")
    sheet.get_by_role("button", name="Log activity").click()
    expect(page.get_by_text("Activity logged.")).to_be_visible()
    work = page.get_by_role("region", name="In your work")
    expect(work.get_by_text("Benchmarked vLLM with a draft model")).to_be_visible()
    expect(work.get_by_role("img", name=re.compile(r"^1 active day "))).to_be_visible()

    server.restart()
    page.reload()
    expect(work.get_by_text("Benchmarked vLLM with a draft model")).to_be_visible()
    page.goto("/me")
    expect(page.get_by_role("button", name=re.compile(r"31 Dec.*: 1 activity, 45 min"))).to_be_visible()


def test_import_review_edit_confirm_and_duplicate(server, page):
    page.goto("/me/import")
    page.get_by_label("Paste a conversation").fill(CHAT)
    page.get_by_role("button", name="Preview").click()
    expect(page.get_by_role("heading", name="Review before saving")).to_be_visible()
    expect(page.get_by_text(FAKE_KEY)).to_have_count(0)
    expect(page.locator(".redaction").first).to_be_visible()
    expect(page.get_by_role("combobox", name="Speaker of turn 1", exact=True)).to_have_value("user")
    expect(page.get_by_role("combobox", name="Speaker of turn 2", exact=True)).to_have_value("assistant")
    page.get_by_role("combobox", name="Speaker of turn 7", exact=True).select_option("unknown")
    finding = page.get_by_label("Finding text").first
    finding.fill("Edited by the owner before saving")
    page.get_by_role("button", name="Save 1 conversation").click()

    page.wait_for_url(re.compile(r"/me/conversations/cnv_"))
    expect(page.get_by_text("Edited by the owner before saving")).to_be_visible()
    expect(page.get_by_text("Unknown speaker")).to_be_visible()
    expect(page.get_by_text(FAKE_KEY)).to_have_count(0)

    page.goto("/me/import")
    page.get_by_label("Paste a conversation").fill(CHAT)
    page.get_by_role("button", name="Preview").click()
    expect(page.get_by_text("Duplicate.")).to_be_visible()
    expect(page.get_by_role("button", name="Save 0 conversations")).to_be_disabled()
    assert server.api("GET", "/conversations")["total"] == 1


def test_two_boxes_make_two_conversations_and_nothing_is_sent_unseen(server, page):
    # A made-up key and offline mode: the dry run builds the payload without calling anyone.
    server.extra_env = {
        "FIREWORKS_API_KEY": "not-a-real-key",
        "RICHARD_FIREWORKS_MODEL_CONVERSATION": "accounts/fireworks/models/test-model",
        "RICHARD_FIREWORKS_INPUT_USD_PER_M": "0.2",
        "RICHARD_FIREWORKS_OUTPUT_USD_PER_M": "0.2",
        "RICHARD_FIREWORKS_RATES_CHECKED_ON": "2026-12-30",
        "RICHARD_MONTHLY_CAP_USD": "5",
    }
    server.restart()
    server.api("PATCH", "/settings", {"external_processing": True})
    page.goto("/me/import")
    page.get_by_label("Paste a conversation").fill(CHAT)
    page.get_by_role("button", name="Add another conversation").click()
    page.get_by_label("Conversation 2").fill(
        "You said:\nWhat is a KV cache?\n\nChatGPT said:\nStored keys and values."
    )
    page.get_by_role("button", name="Preview").click()
    expect(page.get_by_text("2 conversations found.")).to_be_visible()

    page.get_by_role("button", name="Show what would be sent").click()
    payload = page.locator("pre.payload")
    expect(payload).to_contain_text("test-model")
    expect(payload).not_to_contain_text(FAKE_KEY)
    expect(page.get_by_text(re.compile(r"Cost: at most \$"))).to_be_visible()
    # Changing a choice withdraws the send button until the payload is shown again.
    page.get_by_role("combobox", name="Speaker of turn 1", exact=True).first.select_option("unknown")
    expect(page.get_by_role("button", name="Send to Fireworks")).to_have_count(0)
    assert server.api("GET", "/conversations")["total"] == 0


def test_concept_evidence_stays_separate(server, page):
    import_chat(server)
    page.goto("/me/knowledge/speculative-decoding")
    status = page.locator(".observation .cstatus")
    expect(status).to_have_text(re.compile(r"Explored|Encountered|Needs attention"))
    inferred = page.locator("[data-strength=inferred]")
    expect(inferred.locator("li").first).to_be_visible()
    expect(page.locator("[data-strength=self_reported] li")).to_have_count(0)
    expect(page.locator("[data-strength=demonstrated] li")).to_have_count(0)
    page.get_by_role("button", name="I understand this").click()
    expect(page.locator("[data-strength=self_reported] li")).to_have_count(1)
    expect(page.locator("[data-strength=demonstrated] li")).to_have_count(0)
    expect(status).to_have_text(re.compile(r"Understood|Needs attention"))


def test_experiment_cost_formula_and_comparison(server, page):
    page.goto("/me/experiments")
    page.get_by_role("button", name="Add experiment").click()
    sheet = page.get_by_role("dialog", name="Capture")
    sheet.get_by_label("Title").fill("Qwen 32B on H100")
    sheet.get_by_label("Model", exact=True).fill("Qwen 32B")
    sheet.get_by_label("GPU", exact=True).fill("H100")
    sheet.get_by_label("Inference engine").fill("vLLM")
    sheet.get_by_label("Aggregate tokens/s").fill("500")
    sheet.get_by_label("Hourly cost (USD)").fill("1.8")
    sheet.get_by_role("button", name="Save experiment").click()
    page.wait_for_url(re.compile(r"/me/experiments/exp_"))
    # 1.8 / (500 * 3600) * 1,000,000 = 1.00
    expect(page.locator(".big-number")).to_have_text("$1.00")
    expect(page.locator("main .mono.small").first).to_contain_text("3,600")

    server.api(
        "POST",
        "/experiments",
        {
            "title": "Qwen 32B on L40S",
            "model_name": "Qwen 32B",
            "gpu": "L40S",
            "engine": "vLLM",
            "context_length": 8192,
            "aggregate_tps": 220,
            "hourly_cost_usd": 0.9,
        },
    )
    page.goto("/me/experiments")
    page.get_by_label("Compare Qwen 32B on H100").check()
    page.get_by_label("Compare Qwen 32B on L40S").check()
    table = page.get_by_role("region", name="Experiment comparison")
    expect(table.get_by_text("differs").first).to_be_visible()
    expect(page.get_by_role("list", name="Comparison warnings")).to_be_visible()


def test_ai_feed_filters_sorts_marks_and_detail(server, page):
    use_sample(page)
    page.goto("/ai")
    entries = page.locator("[data-feed] article.entry")
    expect(entries.first).to_be_visible()
    for label, sort in [("For the industry", "importance"), ("Newest", "newest"), ("For you", "relevance")]:
        page.get_by_role("button", name=label).click()
        expect(page).to_have_url(re.compile(f"sort={sort}"))
        expected = developments(server, sort=sort)[0]["title"]
        expect(entries.first.locator("h3")).to_have_text(expected)

    page.get_by_role("combobox", name="Kind", exact=True).select_option("paper")
    expect(page).to_have_url(re.compile("kind=paper"))
    expect(entries.first.locator(".entry-meta")).to_contain_text("Paper")
    page.get_by_role("combobox", name="Kind", exact=True).select_option("")
    expect(page).not_to_have_url(re.compile("kind="))
    expect(entries.nth(1)).to_be_visible()

    first = entries.first
    first_id = first.get_attribute("data-dev")
    first.locator("h3 a").focus()
    page.keyboard.press("s")
    expect(first.locator("[data-action=save]")).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("e")
    expect(first.locator("[data-action=explored]")).to_have_attribute("aria-pressed", "true")
    second_id = entries.nth(1).get_attribute("data-dev")
    page.keyboard.press("j")
    page.keyboard.press("h")
    expect(page.locator(f"[data-feed] [data-dev='{second_id}']")).to_have_count(0)
    expect(page.get_by_text("Hidden.")).to_be_visible()

    page.locator(f"[data-feed] [data-dev='{first_id}'] h3 a").click()
    expect(page.get_by_role("heading", name="Sources")).to_be_visible()
    expect(
        page.get_by_role("region", name="Sources").get_by_role("columnheader", name="Role")
    ).to_be_visible()
    expect(page.locator("main .evidence").first).to_be_visible()
    factors = page.get_by_role("region", name="Ranking factors")
    expect(factors.locator("tbody tr")).to_have_count(8)
    page.get_by_role("button", name=re.compile("^Mute ")).click()
    page.get_by_role("button", name="Stop showing this source?").click()
    expect(page.get_by_text(re.compile("muted. Unmute it in Settings"))).to_be_visible()


def test_unknown_facts_and_incomparable_results(server, page):
    use_sample(page)
    models = server.api("GET", "/intel/models?limit=50", workspace="sample")["items"]
    assert models, "sample workspace has no models"
    page.goto(f"/ai/models/{models[0]['id']}")
    expect(page.get_by_role("heading", level=1)).to_have_text(models[0]["name"])
    assert page.locator("main .unknown").count() > 0, "expected at least one unknown field"

    pair = next(
        (
            f"{a['id']},{b['id']}"
            for i, a in enumerate(models)
            for b in models[i + 1 :]
            if any(
                not row["comparable"]
                for row in server.api(
                    "GET", f"/intel/compare?models={a['id']},{b['id']}", workspace="sample"
                )["rows"]
            )
        ),
        None,
    )
    assert pair, "sample data has no incomparable benchmark pair"
    page.goto(f"/ai/benchmarks?models={pair}")
    expect(page.get_by_text("Not comparable.").first).to_be_visible()


def test_self_host_estimate_shows_its_steps(page):
    page.goto("/ai/pricing")
    page.get_by_label("GPU cost per hour (USD)").fill("2")
    page.get_by_label("Aggregate tokens per second").fill("1000")
    page.get_by_label("Busy share of the hour (%)").fill("50")
    page.get_by_role("button", name="Estimate").click()
    # 2 / (1000 * 3600 * 0.5) * 1,000,000 = 1.11
    expect(page.locator(".big-number")).to_have_text("$1.11")
    assert page.locator("ol.steps li").count() >= 2


def test_new_watchlist_appears_on_today(page):
    page.goto("/ai/watchlists")
    page.get_by_role("button", name="New watchlist").click()
    page.get_by_label("Name").first.fill("Inference labs")
    page.get_by_role("group", name="Companies").get_by_role("checkbox").first.check()
    page.get_by_role("button", name="Create watchlist").click()
    expect(page.get_by_text("Watchlist created.")).to_be_visible()
    page.goto("/")
    expect(page.get_by_role("region", name="Your watchlist").get_by_text("Inference labs")).to_be_visible()


@pytest.mark.parametrize("kind", ["conversation", "development"])
def test_command_palette_finds_and_opens_with_the_keyboard(server, page, kind):
    use_sample(page)
    if kind == "conversation":
        title = server.api("GET", "/conversations", workspace="sample")["items"][0]["title"]
        route = r"/me/conversations/"
    else:
        title = developments(server)[0]["title"]
        route = r"/ai/d/"
    page.goto("/")
    expect(page.locator(".spread-ai [data-dev]").first).to_be_visible()
    page.keyboard.press("ControlOrMeta+k")
    box = page.get_by_role("combobox", name="Search everything")
    expect(box).to_be_focused()
    box.press_sequentially("x")
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)  # one press closes, even with text typed
    page.keyboard.press("ControlOrMeta+k")
    box.press_sequentially(title[:40])
    option = page.locator(f"[role=option][data-entity={kind}]").first
    expect(option).to_be_visible()
    for _ in range(12):
        if option.get_attribute("aria-selected") == "true":
            break
        page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.wait_for_url(re.compile(route))


def test_settings_states_refresh_export_and_delete(server, page):
    page.goto("/settings")
    sources = page.get_by_role("region", name="Sources")
    expect(sources.get_by_text("Not configured").first).to_be_visible()

    button = page.get_by_role("button", name="Refresh all due")
    button.click()
    expect(page.get_by_text(re.compile(r"Refresh (finished|failed)"))).to_be_visible(timeout=60_000)
    expect(button).to_be_enabled()
    expect(sources.get_by_text("Failing").first).to_be_visible()

    with page.expect_download() as download:
        page.get_by_role("button", name="Download JSON export").click()
    assert download.value.suggested_filename.endswith(".json")

    server.api("POST", "/activities", {"kind": "worked", "title": "Keep me until confirmed"})
    delete = page.get_by_role("button", name="Delete permanently")
    page.get_by_role("combobox", name="What to delete").select_option("activities")
    expect(delete).to_be_disabled()
    page.get_by_label("Type DELETE to confirm").fill("delete")
    expect(delete).to_be_disabled()
    assert server.api("GET", "/activities")["total"] == 1
    page.get_by_label("Type DELETE to confirm").fill("DELETE")
    delete.click()
    expect(page.get_by_role("status").filter(has_text="Removed:")).to_be_visible()
    assert server.api("GET", "/activities")["total"] == 0


def test_keyboard_path_restores_scroll_and_filters(page):
    use_sample(page)
    page.goto("/")
    links = page.locator(".spread-ai [data-dev] h3 a")
    expect(links.nth(2)).to_be_visible()
    # Tab, never click, until the third development is focused.
    for _ in range(80):
        page.keyboard.press("Tab")
        if page.evaluate(
            "document.activeElement === document.querySelectorAll('.spread-ai [data-dev] h3 a')[2]"
        ):
            break
    expect(links.nth(2)).to_be_focused()
    assert page.evaluate("getComputedStyle(document.activeElement).outlineStyle") != "none"
    href = links.nth(2).get_attribute("href")
    before = page.evaluate("window.scrollY")
    page.keyboard.press("Enter")
    page.wait_for_url(re.compile(r"/ai/d/"))
    expect(page.get_by_role("heading", name="Sources")).to_be_visible()
    page.go_back()
    expect(page.locator(f".spread-ai h3 a[href='{href}']")).to_be_focused()
    assert abs(page.evaluate("window.scrollY") - before) <= 4

    page.goto("/ai?kind=paper&sort=newest")
    entry = page.locator("[data-feed] h3 a").first
    entry.focus()
    page.keyboard.press("Enter")
    page.wait_for_url(re.compile(r"/ai/d/"))
    page.go_back()
    expect(page).to_have_url(re.compile(r"/ai\?kind=paper&sort=newest$"))
    expect(page.get_by_role("combobox", name="Kind", exact=True)).to_have_value("paper")


@pytest.mark.parametrize("width", [390, 360])
def test_phone_today_and_capture_do_not_scroll_sideways(open_page, width):
    page = open_page(width=width, height=844, has_touch=True, is_mobile=True)
    use_sample(page)
    page.goto("/")
    expect(page.locator(".spread-ai [data-dev]").first).to_be_visible()
    no_sideways_scroll(page)
    page.get_by_role("navigation", name="Primary, mobile").get_by_role("button", name="Capture").click()
    sheet = page.get_by_role("dialog", name="Capture")
    expect(sheet).to_be_visible()
    for tab in ["Conversation", "Experiment", "Link or resource", "Project", "Activity"]:
        sheet.get_by_role("tab", name=tab).click()
        inside = sheet.evaluate("d => d.scrollWidth <= d.clientWidth")
        assert inside, f"{tab} form is wider than the sheet"
    no_sideways_scroll(page)


ROUTES = [
    "/",
    "/me",
    "/me/activity",
    "/me/conversations",
    "/me/import",
    "/me/knowledge",
    "/me/gaps",
    "/me/ai-use",
    "/me/projects",
    "/me/experiments",
    "/me/library",
    "/me/analytics",
    "/ai",
    "/ai/models",
    "/ai/capabilities",
    "/ai/papers",
    "/ai/radar",
    "/ai/benchmarks",
    "/ai/compute",
    "/ai/github",
    "/ai/products",
    "/ai/industry",
    "/ai/pricing",
    "/ai/social",
    "/ai/watchlists",
    "/settings",
    "/briefing/day",
    "/briefing/week",
    "/briefing/month",
]


@pytest.mark.parametrize("width", [1440, 360])
def test_every_route_renders_without_errors(open_page, width):
    page = open_page(width=width)
    use_sample(page)
    failed: list[str] = []
    page.on("response", lambda r: r.status >= 400 and failed.append(f"{r.status} {r.url}"))
    for route in ROUTES:
        page.goto(route)
        page.wait_for_load_state("networkidle")
        expect(page.get_by_role("heading", level=1)).to_be_visible()
        expect(page.locator(".error-note"), route).to_have_count(0)
        no_sideways_scroll(page)
    assert not failed, failed


def test_zoom_200_percent_has_no_sideways_scroll(open_page):
    # A 1280px window at 200% zoom lays out like a 640px one.
    page = open_page(width=640, height=450)
    use_sample(page)
    for route in ["/", "/me", "/ai", "/settings", "/me/experiments"]:
        page.goto(route)
        page.wait_for_load_state("networkidle")
        no_sideways_scroll(page)


def test_reduced_motion_runs_no_animation_or_transition(open_page):
    page = open_page(reduced_motion="reduce")
    use_sample(page)
    for route in ["/", "/ai", "/me"]:
        page.goto(route)
        page.wait_for_load_state("networkidle")
        moving = page.evaluate(
            """() => [...document.querySelectorAll('*')].filter((el) => {
                const s = getComputedStyle(el);
                return s.animationName !== 'none' || s.transitionDuration.split(',').some((d) => parseFloat(d) > 0);
            }).map((el) => el.tagName + '.' + el.getAttribute('class'))"""
        )
        assert moving == [], f"{route}: {moving[:5]}"


def test_a_thousand_entries_stay_usable(server, open_page):
    page = open_page()
    for i in range(1000):
        server.api(
            "POST", "/activities", {"kind": "worked", "title": f"Entry number {i} " + "long title " * 8}
        )
    page.goto("/me/activity?kind=worked")
    expect(page.locator("main li.entry").first).to_be_visible(timeout=10_000)
    no_sideways_scroll(page)
    page.goto("/")
    expect(page.get_by_role("heading", level=1)).to_be_visible(timeout=3000)


def test_server_failure_shows_stale_and_error_states(server, page):
    page.goto("/me")
    expect(page.get_by_role("heading", name="Your record")).to_be_visible()
    server.stop()
    page.get_by_role("navigation", name="Me", exact=True).get_by_role("link", name="Projects").click()
    note = page.get_by_role("alert").first
    expect(note).to_contain_text("did not answer")
    expect(note.get_by_role("button", name="Retry")).to_be_visible()
    server.start()
    note.get_by_role("button", name="Retry").click()
    expect(page.get_by_text("No projects yet.")).to_be_visible()

    # With data already on screen, a failed update keeps it and says how old it is.
    page.get_by_role("navigation", name="Primary", exact=True).get_by_role("link", name="Today").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Your first visit")
    server.stop()
    page.get_by_role("button", name="Refresh", exact=True).click()
    expect(page.get_by_text("This is the last page Richard loaded.")).to_be_visible()
    expect(page.get_by_role("heading", level=1)).to_have_text("Your first visit")
