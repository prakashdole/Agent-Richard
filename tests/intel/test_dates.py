"""A bare `from` / `to` date is the owner's calendar day; a datetime stays exact."""

import pytest

from server import clock
from server.intel import modelsdb, pipeline
from server.intel.adapters import Batch, Item

# zone -> (01:30 on 31 Dec, 00:30 on 1 Jan) as the owner's clock reads them, in UTC
NIGHTS = {
    "Asia/Kolkata": ("2026-12-30T20:00:00Z", "2026-12-31T19:00:00Z"),
    "UTC": ("2026-12-31T01:30:00Z", "2027-01-01T00:30:00Z"),
}
THE_31ST = "from=2026-12-31&to=2026-12-31"


def paper(number: str, title: str, published: str) -> Item:
    return Item(native_id=number, url=f"https://arxiv.org/abs/{number}", title=title,
                summary="We study xylophone kernels.", published_at=published, platform="arxiv",
                item_type="paper")  # fmt: skip


@pytest.fixture(params=NIGHTS)
def nights(request, client, conn):
    """A development, paper, capability and model just after midnight on both sides of the 31st."""
    assert client.patch("/api/v1/settings", json={"timezone": request.param}).status_code == 200
    early, after = NIGHTS[request.param]
    items = [paper("2612.00001", "Early xylophone result", early),
             paper("2612.00002", "Following xylophone result", after)]  # fmt: skip
    pipeline.ingest(conn, "hf-daily-papers", Batch(items=items))
    for name, seen in (("Early 3B", early), ("Following 3B", after)):
        model_id = modelsdb.upsert(
            conn, name=name, developer="someone", origin="hub", url="https://example.org/m", facts={}
        )
        conn.execute("UPDATE models SET first_seen_at=? WHERE id=?", (seen, model_id))
    conn.commit()
    for name, when in (("Early", early), ("Following", after)):
        body = {"title": f"{name} xylophone claim", "discovered_at": when}
        assert client.post("/api/v1/intel/capabilities", json=body).status_code == 201
    return early, after


def names(client, path: str) -> list[str]:
    found = client.get(path).json()["items"]
    return sorted((entry.get("title") or entry.get("name")).split()[0] for entry in found)


@pytest.mark.parametrize("path", ["developments", "papers", "capabilities", "models"])
def test_a_bare_date_is_the_owners_day(client, nights, path):
    base = f"/api/v1/intel/{path}?"
    assert names(client, base + "from=2026-12-31") == ["Early", "Following"]
    assert names(client, base + "to=2026-12-31") == ["Early"]
    assert names(client, base + THE_31ST) == ["Early"]
    assert names(client, base + "to=2026-12-30") == []
    assert names(client, base + "from=2027-01-01") == ["Following"]


def test_search_days_are_the_owners_days(client, nights):
    def found(query):
        hits = client.get(f"/api/v1/search?q=xylophone&{query}").json()["items"]
        return sorted({(hit["type"] if "type" in hit else hit["entity_type"], hit["title"].split()[0])
                       for hit in hits})  # fmt: skip

    on_the_day = found(THE_31ST)
    assert {name for _, name in on_the_day} == {"Early"}
    assert {kind for kind, _ in on_the_day} == {"development", "paper", "capability"}


@pytest.mark.parametrize("path", ["developments", "papers", "capabilities", "models"])
def test_a_datetime_stays_exact(client, nights, path):
    early = nights[0]
    base = f"/api/v1/intel/{path}?"
    assert names(client, base + f"from={early}&to={early}") == ["Early"]
    assert names(client, base + f"to={clock.iso(clock.parse(early).replace(second=0))}") == ["Early"]
    one_second_later = early.replace(":00Z", ":01Z")
    assert names(client, base + f"from={one_second_later}") == ["Following"]


def test_a_day_recorded_without_a_time_stays_that_day(client, monkeypatch):
    client.patch("/api/v1/settings", json={"timezone": "America/New_York"})
    body = {"title": "Dated xylophone claim", "discovered_at": "2026-12-31"}
    assert client.post("/api/v1/intel/capabilities", json=body).status_code == 201
    assert names(client, "/api/v1/intel/capabilities?" + THE_31ST) == ["Dated"]
    assert names(client, "/api/v1/intel/capabilities?to=2026-12-30") == []


def test_bounds_across_a_clock_change_and_at_the_ends_of_time():
    london = clock.zone("Europe/London")
    # 29 March 2026 is 23 hours long there.
    assert clock.bounds("2026-03-29", "2026-03-29", london) == (
        "2026-03-29T00:00:00Z",
        "2026-03-29T22:59:59Z",
    )
    india = clock.zone("Asia/Kolkata")
    assert clock.bounds("0001-01-01", "9999-12-31", india) == (None, None)
    assert clock.bounds("nonsense", "", india) == (None, None)
    assert clock.bounds("2026-12-31T01:30:00+05:30", None, india) == ("2026-12-30T20:00:00Z", None)
