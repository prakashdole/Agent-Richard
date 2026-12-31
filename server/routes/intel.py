"""AI Intelligence endpoints (CONTRACT §9, worker B). Mounted under /api/v1."""

import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, Query

from server.deps import get_conn, offset_of, page
from server.errors import ApiError
from server.intel import bench, companies, corrections, group, pipeline, pricing, queries, views
from server.intel import developments as developments_module
from server.intel import shapes as s
from server.intel.context import Context
from server.intel.registry import TRACKED_REPOS

router = APIRouter(prefix="/intel", tags=["intel"])
Sort = Literal["importance", "relevance", "newest"]
# Each parameter gets its own Query object: FastAPI stores the parameter's name on the object,
# so a shared one silently renames every parameter that uses it.


def _page(result: tuple[list, int], offset: int) -> dict:
    return page(result[0], result[1], offset)


# --- developments ------------------------------------------------------------------


@router.get("/developments", response_model=s.Page[s.DevelopmentSummary])
def list_developments(
    q: str | None = Query(None, max_length=300),
    date_from: str | None = Query(None, alias="from", max_length=30),
    date_to: str | None = Query(None, alias="to", max_length=30),
    topic: str | None = Query(None, max_length=300),
    source: str | None = Query(None, max_length=300),
    company: str | None = Query(None, max_length=300),
    model: str | None = Query(None, max_length=300),
    kind: str | None = Query(None, max_length=300),
    subkind: str | None = Query(None, max_length=300),
    evidence: str | None = Query(None, max_length=300),
    sort: Sort = "importance",
    saved: bool = False,
    include_hidden: bool = False,
    new_since_visit: bool = False,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    result = queries.developments(
        conn, q=q, date_from=date_from, date_to=date_to, topic=topic, source=source, company=company,
        model=model, kind=kind, subkind=subkind, evidence=evidence, sort=sort, saved=saved,
        include_hidden=include_hidden, new_since_visit=new_since_visit, limit=limit, offset=offset,
    )  # fmt: skip
    return _page(result, offset)


@router.get("/developments/{dev_id}", response_model=s.DevelopmentDetail)
def get_development(dev_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return queries.development_detail(conn, dev_id)


def _refresh(conn: sqlite3.Connection, ids: list[str], new: set[str] = frozenset()) -> None:
    ctx = Context(conn)
    for dev_id in ids:
        developments_module.refresh(conn, dev_id, ctx, is_new=dev_id in new)


@router.post("/developments/merge", response_model=s.DevelopmentDetail)
def merge_developments(body: s.MergeRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    target = group.merge(conn, body.ids)
    _refresh(conn, [target, *(i for i in body.ids if i != target)])
    return queries.development_detail(conn, target)


@router.post("/developments/{dev_id}/split", response_model=s.DevelopmentDetail)
def split_development(
    dev_id: str, body: s.SplitRequest, conn: sqlite3.Connection = Depends(get_conn)
) -> dict:
    new_dev = group.split(conn, dev_id, body.item_ids)
    _refresh(conn, [dev_id, new_dev])
    return queries.development_detail(conn, dev_id)


@router.post("/developments/{dev_id}/undo", response_model=s.DevelopmentDetail)
def undo_development(dev_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _refresh(conn, group.undo(conn, dev_id))
    return queries.development_detail(conn, dev_id)


@router.post("/manual", response_model=s.DevelopmentDetail, status_code=201)
def add_manual_link(body: s.ManualRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    """A pasted link becomes an item. Pages behind X or Reddit are never fetched."""
    title = body.title or pipeline.page_title(body.url)
    try:
        dev_id = pipeline.add_manual(conn, body.url, title, body.excerpt, body.kind)
    except ValueError as error:
        raise ApiError(422, "invalid", str(error), fields={"url": str(error)}) from None
    if body.note:
        from server.routes.system import add_note

        add_note(conn, "development", dev_id, body.note)
    return queries.development_detail(conn, dev_id)


# --- models ------------------------------------------------------------------------


@router.get("/models", response_model=s.Page[s.ModelSummary])
def list_models(
    q: str | None = Query(None, max_length=300),
    company: str | None = Query(None, max_length=300),
    category: str | None = Query(None, max_length=300),
    open_weights: bool | None = None,
    community: bool | None = None,
    date_from: str | None = Query(None, alias="from", max_length=30),
    date_to: str | None = Query(None, alias="to", max_length=30),
    sort: Literal["newest", "name"] = "newest",
    saved: bool = False,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    result = views.model_list(
        conn, q=q, company=company, category=category, open_weights=open_weights, community=community,
        date_from=date_from, date_to=date_to, sort=sort, saved=saved, limit=limit, offset=offset,
    )  # fmt: skip
    return _page(result, offset)


@router.get("/models/{model_id}", response_model=s.ModelDetail)
def get_model(model_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return views.Models(conn).detail(model_id)


@router.patch("/models/{model_id}", response_model=s.ModelDetail)
def correct_model(model_id: str, body: s.ModelPatch, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    corrections.patch_model(conn, model_id, body.model_dump(exclude_unset=True))
    return views.Models(conn).detail(model_id)


# --- capabilities ------------------------------------------------------------------


@router.get("/capabilities", response_model=s.Page[s.Capability])
def list_capabilities(
    q: str | None = Query(None, max_length=300),
    category: str | None = Query(None, max_length=300),
    evidence: str | None = Query(None, max_length=300),
    date_from: str | None = Query(None, alias="from", max_length=30),
    date_to: str | None = Query(None, alias="to", max_length=30),
    saved: bool = False,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    result = views.capability_list(
        conn, q=q, category=category, evidence=evidence, date_from=date_from, date_to=date_to,
        saved=saved, limit=limit, offset=offset,
    )  # fmt: skip
    return _page(result, offset)


@router.get("/capabilities/{capability_id}", response_model=s.Capability)
def get_capability(capability_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return views.capability(conn, capability_id)


@router.post("/capabilities", response_model=s.Capability, status_code=201)
def create_capability(body: s.CapabilityCreate, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return views.capability(conn, corrections.save_capability(conn, body.model_dump(exclude_unset=True)))


@router.patch("/capabilities/{capability_id}", response_model=s.Capability)
def patch_capability(
    capability_id: str, body: s.CapabilityPatch, conn: sqlite3.Connection = Depends(get_conn)
) -> dict:
    corrections.save_capability(conn, body.model_dump(exclude_unset=True), capability_id)
    return views.capability(conn, capability_id)


# --- papers and technologies -------------------------------------------------------


@router.get("/papers", response_model=s.Page[s.Paper])
def list_papers(
    q: str | None = Query(None, max_length=300),
    topic: str | None = Query(None, max_length=300),
    tag: str | None = Query(None, max_length=300),
    company: str | None = Query(None, max_length=300),
    date_from: str | None = Query(None, alias="from", max_length=30),
    date_to: str | None = Query(None, alias="to", max_length=30),
    sort: Literal["newest", "importance", "relevance", "trending"] = "newest",
    saved: bool = False,
    include_hidden: bool = False,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    result = views.paper_list(
        conn, q=q, topic=topic, tag=tag, company=company, date_from=date_from, date_to=date_to, sort=sort,
        saved=saved, include_hidden=include_hidden, limit=limit, offset=offset,
    )  # fmt: skip
    return _page(result, offset)


@router.get("/papers/{paper_id}", response_model=s.Paper)
def get_paper(paper_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return views.paper(conn, paper_id)


@router.get("/technologies", response_model=s.Page[s.Technology])
def list_technologies(
    q: str | None = Query(None, max_length=300),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    return _page(views.technology_list(conn, q=q, limit=limit, offset=offset), offset)


@router.get("/technologies/{technology_id}", response_model=s.Technology)
def get_technology(technology_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return views.technology(conn, technology_id)


# --- benchmarks --------------------------------------------------------------------


@router.get("/benchmarks", response_model=s.BenchmarkPage)
def list_benchmarks(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    items = bench.benchmarks(conn)
    return {**page(items, len(items), 0), "attributions": bench.attributions(conn)}


@router.get("/benchmarks/results", response_model=s.ResultPage)
def list_results(
    benchmark: str | None = Query(None, max_length=300),
    model: str | None = Query(None, max_length=300),
    reported_by: Literal["company", "independent"] | None = None,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    result = bench.results_page(
        conn, benchmark=benchmark, model=model, reported_by=reported_by, limit=limit, offset=offset
    )
    credits = bench.attributions(conn, benchmark=benchmark, model=model, reported_by=reported_by)
    return {**_page(result, offset), "attributions": credits}


@router.post("/benchmarks/results", response_model=s.BenchmarkResult, status_code=201)
def add_result(body: s.ResultCreate, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return bench.add_result(conn, body.model_dump())


@router.get("/compare", response_model=s.Comparison)
def compare_models(
    models: str = Query("", max_length=600), conn: sqlite3.Connection = Depends(get_conn)
) -> dict:
    return bench.compare(conn, models.split(","))


# --- repositories and engines ------------------------------------------------------


@router.get("/engines", response_model=s.Page[s.Release])
def engine_releases(
    repo: str | None = Query(None, max_length=300),
    q: str | None = Query(None, max_length=300),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    result = views.releases(conn, list(TRACKED_REPOS), repo=repo, q=q, limit=limit, offset=offset)
    return _page(result, offset)


@router.get("/repos", response_model=s.Page[s.Repo])
def list_repos(
    q: str | None = Query(None, max_length=300),
    category: str | None = Query(None, max_length=300),
    maintenance: str | None = Query(None, max_length=300),
    sort: Literal["growth", "stars", "new"] = "stars",
    saved: bool = False,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    result = views.repo_list(
        conn, q=q, category=category, maintenance=maintenance, sort=sort, saved=saved, limit=limit,
        offset=offset,
    )  # fmt: skip
    return _page(result, offset)


@router.get("/repos/{owner}/{name}", response_model=s.Repo)
def get_repo(owner: str, name: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return views.repo(conn, f"{owner}/{name}")


# --- prices ------------------------------------------------------------------------


@router.get("/prices", response_model=s.Page[s.PricePoint])
def list_prices(
    model: str | None = Query(None, max_length=300),
    provider: str | None = Query(None, max_length=300),
    kind: str | None = Query(None, max_length=300),
    gpu: str | None = Query(None, max_length=300),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    result = pricing.current(
        conn, model=model, provider=provider, kind=kind, gpu=gpu, limit=limit, offset=offset
    )
    return _page(result, offset)


@router.get("/prices/history", response_model=s.Page[s.PricePoint])
def price_history(
    model: str | None = Query(None, max_length=300),
    provider: str | None = Query(None, max_length=300),
    kind: str | None = Query(None, max_length=300),
    gpu: str | None = Query(None, max_length=300),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    points = pricing.history(conn, model=model, provider=provider, kind=kind, gpu=gpu)
    return page(points, len(points), 0)


@router.get("/prices/changes", response_model=s.Page[s.PriceChange])
def price_changes(days: int = Query(30, ge=1, le=3650), conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    items = pricing.changes(conn, days)
    return page(items, len(items), 0)


@router.get("/prices/cheapest", response_model=s.Page[s.PricePoint])
def cheapest_providers(
    model: str = Query(..., min_length=1, max_length=200), conn: sqlite3.Connection = Depends(get_conn)
) -> dict:
    items = pricing.cheapest(conn, model)
    return page(items, len(items), 0)


@router.post("/selfhost-estimate", response_model=s.SelfHostEstimate)
def selfhost_estimate(body: s.SelfHostRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return pricing.selfhost_estimate(conn, **body.model_dump())


# --- companies and watchlists ------------------------------------------------------


@router.get("/companies", response_model=s.Page[s.Company])
def list_companies(
    q: str | None = Query(None, max_length=300),
    watched: bool | None = None,
    limit: int = Query(100, ge=1, le=200),
    cursor: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    offset = offset_of(cursor)
    return _page(companies.listing(conn, q=q, watched=watched, limit=limit, offset=offset), offset)


@router.post("/companies", response_model=s.Company, status_code=201)
def create_company(body: s.CompanyCreate, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return companies.create(conn, body.model_dump())


@router.patch("/companies/{company_id}", response_model=s.Company)
def patch_company(
    company_id: str, body: s.CompanyPatch, conn: sqlite3.Connection = Depends(get_conn)
) -> dict:
    return companies.update(conn, company_id, body.model_dump(exclude_unset=True))


@router.get("/companies/{company_id}", response_model=s.CompanyDetail)
def get_company(company_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return companies.detail(conn, company_id)


@router.get("/watchlists", response_model=s.Page[s.Watchlist])
def list_watchlists(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    items = companies.watchlists(conn)
    return page(items, len(items), 0)


@router.post("/watchlists", response_model=s.Watchlist, status_code=201)
def create_watchlist(body: s.WatchlistCreate, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return companies.save_watchlist(conn, body.model_dump())


@router.patch("/watchlists/{watchlist_id}", response_model=s.Watchlist)
def patch_watchlist(
    watchlist_id: str, body: s.WatchlistPatch, conn: sqlite3.Connection = Depends(get_conn)
) -> dict:
    return companies.save_watchlist(conn, body.model_dump(exclude_none=True), watchlist_id)


@router.delete("/watchlists/{watchlist_id}", response_model=s.Deleted)
def delete_watchlist(watchlist_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    companies.delete_watchlist(conn, watchlist_id)
    return {"deleted": True}
