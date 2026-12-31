"""Equations, full export upload, phone feed, settings pickers, credits and X spending."""

import io
import json
import re
import zipfile

from conftest import no_sideways_scroll, use_sample
from playwright.sync_api import expect

# --- equations ---------------------------------------------------------------------------

LONG = (
    "$$"
    + "".join(f"\\sum_{{i={i}}}^{{n}}x_{{i}}^{{2}}+\\frac{{\\alpha_{{{i}}}}}{{\\beta}}" for i in range(9))
    + "$$"
)
QUESTION = (
    "What is TTFT? Inline $t_{\\text{prefill}} = \\frac{n}{v}$ and in display form:\n\n"
    "$$\\mathrm{TTFT} = t_{\\text{prefill}} + \\frac{n_{\\text{prompt}}}{\\text{throughput}}$$"
)
ANSWER = (
    "Yes. A long form with no spaces:\n\n" + LONG + "\n\nThe variance is σ² = Σ(xᵢ − μ)² / n.\n\n"
    "$$\n\\begin{aligned}\n  a &= b + c \\\\\n  d &\\leq e < f > g\n\\end{aligned}\n$$"
)
FOLLOW_UP = "Is σ² = Σ(xᵢ − μ)² / n the population variance, not <b>the sample one</b>?"
TURNS = [QUESTION, ANSWER, FOLLOW_UP, "It is the population variance."]
LATEX_CHAT = "".join(
    f"{'You' if i % 2 == 0 else 'ChatGPT'} said:\n{text}\n\n" for i, text in enumerate(TURNS)
)


def turn_texts(page) -> list[str]:
    return page.locator(".turn p.pre").evaluate_all("nodes => nodes.map(n => n.textContent)")


def formula_stays_inside(page) -> None:
    """The long formula wraps within its own turn and the page never scrolls sideways."""
    block = page.locator(".turn p.pre").nth(1)
    wide, box = block.evaluate("n => [n.scrollWidth, n.getBoundingClientRect()]")
    assert wide <= box["width"] + 1 and box["x"] + box["width"] <= page.viewport_size["width"]
    no_sideways_scroll(page)


def test_equations_are_kept_exactly_and_stay_inside_the_page(server, open_page):
    assert len(LONG) >= 300 and " " not in LONG
    page = open_page(width=390, height=844, has_touch=True, is_mobile=True)
    page.goto("/me/import")
    page.get_by_label("Paste a conversation").fill(LATEX_CHAT)
    page.get_by_role("button", name="Preview").click()
    expect(page.get_by_role("heading", name="Review before saving")).to_be_visible()
    assert turn_texts(page) == TURNS
    expect(page.locator(".redaction")).to_have_count(0)  # formulas are not mistaken for secrets
    formula_stays_inside(page)

    page.get_by_role("button", name="Save 1 conversation").click()
    page.wait_for_url(re.compile(r"/me/conversations/cnv_"))
    expect(page.locator(".turn p.pre").first).to_be_visible()
    assert turn_texts(page) == TURNS
    formula_stays_inside(page)
    saved = server.api("GET", f"/conversations/{page.url.rsplit('/', 1)[1]}")
    assert [t["text"] for t in saved["turns"]] == TURNS

    for route in ["/", "/me", "/me/conversations", "/me/activity", "/me/ai-use", "/me/analytics", "/me/gaps"]:
        page.goto(route)
        page.wait_for_load_state("networkidle")
        no_sideways_scroll(page)


# --- full export -------------------------------------------------------------------------


def chatgpt_export(count: int) -> bytes:
    def conversation(i: int) -> dict:
        def node(parent, children, role=None, text=""):
            message = None
            if role:
                content = {"content_type": "text", "parts": [text]}
                message = {"author": {"role": role}, "content": content, "metadata": {}}
            return {"parent": parent, "children": children, "message": message}

        at = 1_790_000_000 + i * 86_400
        return {
            "title": f"Export chat {i:02d}",
            "create_time": at,
            "update_time": at + 60,
            "conversation_id": f"c{i}",
            "current_node": "a",
            "mapping": {
                "r": node(None, ["u"]),
                "u": node("r", ["a"], "user", f"Question {i}: how does the KV cache grow?"),
                "a": node("u", [], "assistant", f"Answer {i}: it keeps keys and values of earlier tokens."),
            },
        }

    return json.dumps([conversation(i) for i in range(count)]).encode()


def choose(page, name: str, body: bytes) -> None:
    page.get_by_label("Export file (.zip").set_input_files(
        {"name": name, "mimeType": "application/octet-stream", "buffer": body}
    )
    page.get_by_role("button", name="Upload and list conversations").click()


def test_full_export_is_listed_and_imported_in_batches(server, page):
    export = chatgpt_export(55)
    page.goto("/me/import")
    choose(page, "conversations.json", export)
    page.wait_for_url(re.compile(r"index="))
    expect(page.locator(".page-meta")).to_contain_text("55 conversations: 55 new, 0 already imported")
    expect(page.get_by_text("deleted when you cancel, after 30 minutes unused")).to_be_visible()
    expect(page.locator("li.pick")).to_have_count(50)

    page.get_by_role("searchbox", name="Title").fill("chat 07")
    page.keyboard.press("Enter")
    expect(page.locator("li.pick")).to_have_count(1)
    page.get_by_role("checkbox", name="Select Export chat 07").check()
    page.get_by_role("searchbox", name="Title").fill("chat 12")
    page.keyboard.press("Enter")
    page.get_by_role("checkbox", name="Select Export chat 12").check()
    page.get_by_role("button", name="Review 2 selected").click()
    expect(page.locator("article.import-card")).to_have_count(2)
    page.get_by_role("button", name="Save 2 conversations").click()
    page.wait_for_url(re.compile(r"index="))
    expect(page.get_by_text("Done: imported")).to_have_count(2)

    page.get_by_role("searchbox", name="Title").fill("")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Review next 50").click()
    expect(page.locator("article.import-card")).to_have_count(50)
    expect(page.get_by_text("3 more conversations waiting after this batch")).to_be_visible()
    expect(page.locator(".turn")).to_have_count(0)  # long batches start folded
    page.get_by_role("button", name=re.compile("^Show 2 turns")).first.click()
    expect(page.locator(".turn")).to_have_count(2)
    page.get_by_label("Import this conversation").first.uncheck()
    page.get_by_role("button", name="Save 49 conversations").click()
    page.wait_for_url(re.compile(r"index="))

    page.get_by_role("button", name="Review next 50").click()
    expect(page.locator("article.import-card")).to_have_count(3)
    page.get_by_role("button", name="Save 3 conversations").click()
    expect(page.get_by_role("heading", name="Upload finished")).to_be_visible()
    assert server.api("GET", "/conversations")["total"] == 54

    page.goto("/me/import")
    choose(page, "conversations.json", export)
    expect(page.locator(".page-meta")).to_contain_text("1 new, 54 already imported")
    page.get_by_role("button", name="Cancel and delete the upload").click()
    page.get_by_role("button", name="Delete the uploaded file?").click()
    expect(page.get_by_role("heading", name="Import conversations")).to_be_visible()
    assert not list((server.data_dir / "imports").glob("*.upload"))


def test_full_export_on_a_phone_and_refusals_are_shown(open_page):
    page = open_page(width=390, height=844, has_touch=True, is_mobile=True)
    page.goto("/me/import")
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as archive:
        archive.writestr("conversations.json", chatgpt_export(2))
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as archive:
        archive.writestr("export-part-1.zip", inner.getvalue())
    choose(page, "privacy-portal.zip", outer.getvalue())
    note = page.locator("form .error-note")
    expect(note).to_contain_text(re.compile("unzip", re.IGNORECASE))

    choose(page, "conversations.json", chatgpt_export(2))
    page.wait_for_url(re.compile(r"index="))
    expect(page.locator("li.pick")).to_have_count(2)
    no_sideways_scroll(page)
    page.get_by_role("button", name="Review next 50").click()
    page.get_by_role("button", name="Back without saving").click()
    page.wait_for_url(re.compile(r"index="))
    expect(page.locator("li.pick")).to_have_count(2)  # the upload is still there


# --- phone feed ---------------------------------------------------------------------------


def test_phone_feed_shows_the_first_development_on_the_first_screen(open_page):
    page = open_page(width=390, height=844, has_touch=True, is_mobile=True)
    use_sample(page)
    page.goto("/ai")
    title = page.locator("[data-feed] article.entry h3").first
    expect(title).to_be_visible()
    box = title.bounding_box()
    assert box and box["y"] + box["height"] < 844 - 60, f"first development starts too low: {box}"
    expect(page.get_by_role("button", name="For you")).to_be_visible()
    expect(page.get_by_role("combobox", name="Kind", exact=True)).to_be_hidden()
    page.get_by_text("More filters").click()
    page.get_by_role("combobox", name="Kind", exact=True).select_option("paper")
    expect(page.get_by_text("More filters (1 on)")).to_be_visible()
    expect(page.locator("[data-feed] .entry-meta").first).to_contain_text("Paper")
    no_sideways_scroll(page)


def test_only_feeds_highlight_new_items(open_page):
    page = open_page()
    use_sample(page)
    page.goto("/")
    expect(page.locator(".spread-ai [data-dev]").first).to_be_visible()
    expect(page.locator("main .hl")).to_have_count(0)
    page.goto("/ai?sort=newest")
    expect(page.locator("[data-feed] .hl").first).to_be_visible()


# --- settings ----------------------------------------------------------------------------


def test_topics_are_picked_by_name_and_queries_are_one_per_line(server, page):
    page.goto("/settings")
    profile = page.get_by_role("region", name="Profile and interests")
    chosen = profile.get_by_role("list", name="Followed topics")
    profile.get_by_role("combobox", name="Add a topic by name").fill("backpropagation")
    profile.get_by_role("button", name="Add topic").click()
    expect(chosen.get_by_role("button", name="Stop following Backpropagation")).to_be_visible()
    profile.get_by_role("button", name="Stop following Speculative decoding").click()
    profile.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved.").last).to_be_visible()
    followed = server.api("GET", "/settings")["followed_topics"]
    assert "backpropagation" in followed and "speculative-decoding" not in followed

    queries = ["(vLLM OR SGLang) -is:retweet", "from:one OR from:two, with a comma"]
    searches = page.get_by_role("region", name="Schedule and searches")
    searches.get_by_label("X search queries, one per line").fill("\n\n".join(queries) + "\n\n")
    searches.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved.").last).to_be_visible()
    assert server.api("GET", "/settings")["x_queries"] == queries


def test_x_spending_says_why_it_is_off_and_what_a_refresh_can_cost(server, page):
    page.goto("/settings")
    spending = page.get_by_role("region", name="X spending")
    expect(spending).to_contain_text("Missing: RICHARD_X_BEARER_TOKEN")
    expect(spending).to_contain_text("A cap of zero means no paid calls")
    expect(spending).to_contain_text("Cost unknown until the price is set")

    server.extra_env = {
        "RICHARD_X_BEARER_TOKEN": "not-a-real-token",
        "RICHARD_X_USD_PER_POST_READ": "0.005",
        "RICHARD_X_RATES_CHECKED_ON": "2026-12-30",
    }
    server.restart()
    page.reload()
    expect(spending).to_contain_text(re.compile(r"At most \$\d+\.\d+ per refresh"))
    expect(spending).to_contain_text("a monthly cap above 0")
    expect(page.get_by_role("region", name="API usage").get_by_role("rowheader", name="X")).to_be_visible()

    # A cap smaller than one refresh: the source says it is blocked, and why.
    server.extra_env["RICHARD_X_MONTHLY_CAP_USD"] = "0.05"
    server.restart()
    server.api("PATCH", "/sources/x", {"enabled": True})
    page.reload()
    row = page.locator("tr[data-source=x]")
    expect(row.get_by_text("Blocked", exact=True)).to_be_visible()
    expect(row).to_contain_text("of your $0.05 monthly X cap")
    expect(row.get_by_role("button", name=re.compile("^Refresh"))).to_be_disabled()


# --- community models and data credits ----------------------------------------------------

CREDIT = {
    "source_name": "Epoch AI",
    "licence": "CC BY 4.0",
    "licence_url": "https://creativecommons.org/licenses/by/4.0/",
    "source_url": "https://epoch.ai/data",
}


def test_community_uploads_are_apart_and_licensed_data_is_credited(page):
    # Sample data has neither, so add the two fields to the real responses.
    asked: list[str] = []

    def models(route):
        asked.append(route.request.url)
        # The sample has no community models, so borrow the lab rows for that filter.
        response = route.fetch(url=route.request.url.replace("community=1", "community=0"))
        data = response.json()
        for item in data["items"]:
            item["community"] = "community=1" in route.request.url
        route.fulfill(response=response, json=data)

    def credited(route):
        response = route.fetch()
        data = response.json()
        data["attributions"] = [CREDIT]
        route.fulfill(response=response, json=data)

    use_sample(page)
    page.route(re.compile(r"/api/v1/intel/models\?"), models)
    page.route(re.compile(r"/api/v1/intel/(compare|benchmarks/results)\?"), credited)
    page.goto("/ai/models")
    expect(page.get_by_role("region", name="Models").locator("tbody tr").first).to_be_visible()
    assert "community=0" in asked[-1]
    expect(page.get_by_text("Community upload", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Community uploads").click()
    expect(page.get_by_text("Community upload", exact=True).first).to_be_visible()
    assert "community=1" in asked[-1]

    page.get_by_role("button", name="Both").click()
    page.goto("/ai/benchmarks")
    credit = page.get_by_text("Data from Epoch AI")
    expect(credit).to_have_count(1)
    page.get_by_role("checkbox").nth(0).check()
    page.get_by_role("checkbox").nth(1).check()
    expect(credit).to_have_count(2)
    expect(page.get_by_role("link", name="CC BY 4.0").first).to_have_attribute("href", CREDIT["licence_url"])
