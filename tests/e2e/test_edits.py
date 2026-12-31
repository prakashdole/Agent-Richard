"""Every form that writes, used once against the real server."""

import re

import pytest
from conftest import ROOT, use_sample
from playwright.sync_api import expect

CHAT = (ROOT / "tests" / "fixtures" / "personal" / "sample_chat.txt").read_text()


@pytest.fixture
def writes(page):
    """Fail if any write is rejected by the server."""
    failed: list[str] = []
    page.on(
        "response",
        lambda r: r.request.method != "GET" and r.status >= 400 and failed.append(f"{r.status} {r.url}"),
    )
    yield failed
    assert not failed, failed


def said(page, text: str) -> None:
    expect(page.get_by_text(text).last).to_be_visible()


def test_activity_edit_and_delete(server, page, writes):
    server.api("POST", "/activities", {"kind": "problem", "title": "Old title", "state": "open"})
    page.goto("/me/activity?kind=problem")
    page.get_by_role("button", name="Edit").click()
    page.get_by_label("What did you do?").fill("New title")
    page.get_by_role("combobox", name="State").select_option("done")
    page.get_by_role("button", name="Save changes").click()
    said(page, "Activity updated.")
    expect(page.get_by_role("heading", name="New title")).to_be_visible()
    page.get_by_role("button", name="Delete").click()
    page.get_by_role("button", name="Delete this activity?").click()
    said(page, "Activity deleted.")
    assert server.api("GET", "/activities")["total"] == 0


def test_project_events_and_library(server, page, writes):
    page.goto("/me/projects")
    page.get_by_role("button", name="Add project").click()
    sheet = page.get_by_role("dialog", name="Capture")
    sheet.get_by_label("Name", exact=True).fill("Gateway")
    sheet.get_by_label("Technologies (comma separated)").fill("vLLM, CUDA")
    sheet.get_by_label("GitHub repositories").fill("https://github.com/vllm-project/vllm")
    sheet.get_by_role("button", name="Add project").click()
    page.wait_for_url(re.compile(r"/me/projects/prj_"))
    page.get_by_role("combobox", name="Add").select_option("problem")
    page.get_by_label("Title").fill("Latency spikes")
    page.get_by_role("button", name="Add to project").click()
    said(page, "Added to the project.")
    page.get_by_role("button", name="Mark done").click()
    expect(page.get_by_role("button", name="Reopen")).to_be_visible()
    page.get_by_role("button", name="Edit", exact=True).click()
    page.get_by_label("Current stage").fill("Load testing")
    page.get_by_role("button", name="Save changes").click()
    said(page, "Project updated.")

    page.goto("/me/library")
    page.get_by_role("button", name="Save a link or note").click()
    sheet = page.get_by_role("dialog", name="Capture")
    sheet.get_by_label("Link (leave empty").fill("https://instagram.com/p/abc")
    sheet.get_by_role("button", name="Save", exact=True).click()
    expect(sheet.get_by_text("Instagram links are not accepted.")).to_be_visible()
    sheet.get_by_label("Link (leave empty").fill("https://arxiv.org/abs/2211.17192")
    sheet.get_by_role("combobox", name="Kind").select_option("book")
    sheet.get_by_label("Title").fill("Speculative decoding")
    sheet.get_by_label("Also add it to the AI feed").check()
    sheet.get_by_role("button", name="Save", exact=True).click()
    said(page, "Saved to your library.")
    page.get_by_role("combobox", name="Status").select_option("reading")
    said(page, "Marked reading.")
    page.get_by_role("button", name="Annotate").click()
    page.get_by_label("Progress (%)").fill("40")
    page.get_by_label("Your notes").fill("Acceptance rule is the key part")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("40% of the way through")).to_be_visible()
    page.get_by_role("button", name="Remove").click()
    page.get_by_role("button", name="Remove from library?").click()
    said(page, "Removed.")


def test_findings_and_conversation_details(server, page, writes):
    page.goto("/me/import")
    page.get_by_label("Paste a conversation").fill(CHAT)
    page.get_by_role("button", name="Preview").click()
    page.get_by_role("button", name="Add a finding").click()
    expect(page.locator("input[aria-label='Finding text']:focus")).to_have_value("")
    page.keyboard.type("Something I noticed myself")
    page.get_by_role("button", name="Save 1 conversation").click()
    page.wait_for_url(re.compile(r"/me/conversations/cnv_"))
    expect(page.get_by_text("Something I noticed myself")).to_be_visible()

    finding = page.locator(".finding").first
    finding.get_by_role("button", name="Reject").click()
    said(page, "Finding rejected.")
    finding.get_by_role("button", name="Restore").click()
    finding.get_by_role("button", name="Edit").click()
    finding.get_by_label("Text").fill("Corrected by hand")
    finding.get_by_role("button", name="Save finding").click()
    said(page, "Finding updated.")

    add = page.get_by_role("region", name="Add a finding")
    add.get_by_label("Text").fill("Added after saving")
    add.get_by_role("button", name="Add finding").click()
    said(page, "Finding added.")

    page.get_by_role("button", name="Edit details").click()
    page.get_by_label("Model").fill("GPT-5")
    page.get_by_role("button", name="Save", exact=True).click()
    said(page, "Conversation updated.")
    page.get_by_role("button", name="Add to library").click()
    said(page, "Added to your library.")
    page.get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("button", name="Delete conversation and findings?").click()
    page.wait_for_url(re.compile(r"/me/conversations$"))
    assert server.api("GET", "/conversations")["total"] == 0


def test_concept_controls(server, page, writes):
    page.goto("/me/knowledge/kv-cache")
    page.get_by_role("button", name="Follow topic").or_(page.get_by_role("button", name="Following")).click()
    said(page, "topic")
    page.get_by_role("combobox", name="Override status").select_option("verified")
    said(page, "Status set by you.")
    page.get_by_role("combobox", name="Override status").select_option("")
    page.get_by_label("In my curriculum").click()
    said(page, "Curriculum updated.")
    page.get_by_text("Record work that demonstrates it").click()
    page.get_by_label("What shows it?").fill("Implemented a paged KV cache")
    page.get_by_role("button", name="Record evidence").click()
    said(page, "Evidence recorded.")
    page.goto("/me/knowledge")
    page.get_by_text("Add a concept that is missing").click()
    page.get_by_label("Name").fill("Ring attention")
    page.get_by_role("button", name="Add concept").click()
    page.wait_for_url(re.compile(r"/me/knowledge/ring-attention"))


def test_development_notes_merge_and_undo(server, page, writes):
    use_sample(page)
    papers = server.api("GET", "/intel/developments?kind=paper&limit=40", workspace="sample")["items"]
    detail = next(
        d
        for d in (server.api("GET", f"/intel/developments/{p['id']}", workspace="sample") for p in papers)
        if d["related"]
    )
    page.goto(f"/ai/d/{detail['id']}")
    page.get_by_label("Add a note").fill("Check the acceptance rate")
    page.get_by_role("button", name="Add note").click()
    said(page, "Note added.")
    page.get_by_role("button", name="Edit", exact=True).click()
    page.get_by_role("textbox", name="Note", exact=True).fill("Checked")
    page.locator("main form").get_by_role("button", name="Save", exact=True).click()
    said(page, "Note saved.")
    page.get_by_role("button", name="Add to library").click()
    said(page, "Added to your library.")
    page.get_by_role("button", name="Same story: merge into this one").first.click()
    page.get_by_role("button", name="Merge these two?").click()
    said(page, "Merged.")
    undo = page.get_by_role("button", name="Undo last merge or split")
    expect(undo).to_be_enabled()
    undo.click()
    said(page, "Undone.")


def test_corrections_need_a_source(server, page, writes):
    use_sample(page)
    model = server.api("GET", "/intel/models?limit=1", workspace="sample")["items"][0]
    page.goto(f"/ai/models/{model['id']}")
    header = page.locator(".page-actions")
    header.get_by_role("button", name="Save", exact=True).click()
    expect(header.get_by_role("button", name="Saved", exact=True)).to_be_visible()
    page.get_by_text("Correct or add a fact").click()
    page.get_by_role("combobox", name="Field").select_option("license")
    page.get_by_label("Value").fill("Apache 2.0")
    page.get_by_label("Source link").fill("https://example.org/licence")
    page.get_by_role("button", name="Save fact").click()
    said(page, "Fact saved with its source.")

    page.goto("/ai/benchmarks")
    page.get_by_text("Record a result you have a source for").click()
    page.get_by_label("Score").fill("71.5")
    page.get_by_label("Source name").fill("Example evaluator")
    page.get_by_label("Source link").fill("https://example.org/eval")
    page.get_by_role("button", name="Record result").click()
    said(page, "Result recorded.")

    page.goto("/ai/capabilities")
    page.get_by_role("button", name="Record a demonstration").click()
    page.get_by_label("Title").fill("Reads a torn receipt")
    page.get_by_label("Link to the demonstration").fill("https://example.org/demo")
    page.get_by_role("button", name="Record", exact=True).click()
    said(page, "Demonstration recorded.")


def test_watchlists_and_companies(server, page, writes):
    page.goto("/ai/watchlists")
    page.get_by_role("button", name="Edit").first.click()
    page.get_by_label("Topics (comma separated)").fill("kv-cache")
    page.get_by_role("button", name="Save watchlist").click()
    said(page, "Watchlist saved.")
    page.get_by_text("Add a company or researcher").click()
    page.get_by_label("Name").fill("A Researcher")
    page.get_by_role("combobox", name="Kind").select_option("researcher")
    page.get_by_role("button", name="Add", exact=True).click()
    said(page, "Added to watched companies.")
    page.get_by_role("button", name="Delete").first.click()
    page.get_by_role("button", name="Delete watchlist?").click()
    said(page, "Watchlist deleted.")


def test_settings_save_export_and_restore(server, page, writes, tmp_path):
    server.api("POST", "/activities", {"kind": "worked", "title": "Survives a restore"})
    page.goto("/settings")
    profile = page.get_by_role("region", name="Profile and interests")
    profile.get_by_label("Name", exact=True).fill("P")
    profile.get_by_role("button", name="Save").click()
    said(page, "Saved.")
    for title in ["Your startup and tools", "Curriculum", "Ranking weights", "Schedule and searches"]:
        page.get_by_role("region", name=title).get_by_role("button", name="Save").click()
    page.get_by_label("Refresh sources automatically").click()
    page.get_by_role("checkbox", name=re.compile("^Mute ")).first.click()

    export = page.get_by_role("region", name="Export")
    export.get_by_label("Passphrase").fill("correct horse battery")
    with page.expect_download() as download:
        export.get_by_role("button", name="Download encrypted archive").click()
    archive = tmp_path / "backup.richard"
    download.value.save_as(archive)
    assert "Survives a restore" not in archive.read_text()

    server.api("POST", "/delete", {"scope": "activities", "confirm": "DELETE"})
    restore = page.get_by_role("region", name="Restore")
    restore.get_by_label("Encrypted archive").set_input_files(archive)
    restore.get_by_label("Passphrase").fill("correct horse battery")
    restore.get_by_label("Type RESTORE to confirm").fill("RESTORE")
    restore.get_by_role("button", name="Restore").click()
    said(page, "Restored.")
    assert server.api("GET", "/activities")["total"] == 1
