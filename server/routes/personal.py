"""Personal Tracking endpoints (CONTRACT §9, worker C). Mounted under `/api/v1`."""

from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from starlette.concurrency import run_in_threadpool

from server.deps import get_conn, offset_of, page
from server.personal import (
    activities,
    analytics,
    connect,
    conversations,
    dependency,
    experiments,
    gaps,
    importer,
    jobs,
    knowledge,
    library,
    projects,
    uploads,
)
from server.personal import schemas as s

__all__ = ["jobs", "router"]  # importing `jobs` registers the background handlers with the app


def _prepare(conn: sqlite3.Connection = Depends(get_conn)) -> None:
    """Expired raw text goes, and knowledge catches up with marks, before any personal request."""
    uploads.purge(conn)
    conn.commit()  # stays deleted even if this request fails; no lock is held during an upload
    knowledge.sync_marks(conn)
    conn.commit()


router = APIRouter(tags=["personal"], dependencies=[Depends(_prepare)], on_startup=[uploads.startup])

Conn = Depends(get_conn)
Limit = Query(50, ge=1, le=200)
From = Query(None, alias="from")
To = Query(None, alias="to")


def _sent(body) -> dict:
    """Only the fields the caller actually sent, so an explicit null can clear a value."""
    return body.model_dump(exclude_unset=True)


def _paged(result: tuple[list, int], cursor: str | None) -> dict:
    items, total = result
    return page(items, total, offset_of(cursor))


# --- activities --------------------------------------------------------------------------


@router.get("/activities", response_model=s.Page[s.Activity])
def list_activities(
    q: str | None = None,
    kind: str | None = None,
    topic: str | None = None,
    source: str | None = None,
    project: str | None = None,
    state: str | None = None,
    start: str | None = From,
    end: str | None = To,
    limit: int = Limit,
    cursor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    found = activities.listing(
        conn,
        q=q,
        kind=kind,
        topic=topic,
        source=source,
        project=project,
        state=state,
        start=start,
        end=end,
        limit=limit,
        offset=offset_of(cursor),
    )
    return _paged(found, cursor)


@router.post("/activities", response_model=s.Activity, status_code=201)
def create_activity(body: s.ActivityCreate, conn: sqlite3.Connection = Conn) -> dict:
    return activities.create(conn, body.model_dump())


@router.patch("/activities/{activity_id}", response_model=s.Activity)
def patch_activity(activity_id: str, body: s.ActivityPatch, conn: sqlite3.Connection = Conn) -> dict:
    return activities.update(conn, activity_id, _sent(body))


@router.delete("/activities/{activity_id}", response_model=s.Removal)
def delete_activity(activity_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return activities.delete(conn, activity_id)


@router.get("/activity/heatmap", response_model=list[s.HeatmapDay])
def activity_heatmap(start: str | None = From, end: str | None = To, conn: sqlite3.Connection = Conn) -> list:
    return activities.heatmap(conn, start, end)


@router.get("/activity/history", response_model=s.ActivityHistory)
def activity_history(
    period: Literal["day", "week", "month"] = "week",
    anchor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    return activities.history(conn, period, anchor)


# --- imports -----------------------------------------------------------------------------


@router.post("/imports/preview", response_model=s.ImportPreview)
def import_preview(body: s.PreviewRequest, conn: sqlite3.Connection = Conn) -> dict:
    return importer.preview(conn, body.model_dump())


@router.post(
    "/imports/upload",
    response_model=s.ImportIndex,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def import_upload(
    request: Request, name: str = Query(..., min_length=1, max_length=255), conn: sqlite3.Connection = Conn
) -> dict:
    upload_id = uploads.new_upload_id()
    await uploads.receive(request, upload_id)
    return await run_in_threadpool(uploads.index, conn, upload_id, name)


@router.get("/imports/index/{index_id}", response_model=s.ImportIndex)
def import_index(
    index_id: str,
    q: str | None = None,
    start: str | None = From,
    end: str | None = To,
    status: Literal["new", "duplicate", "revision"] | None = None,
    limit: int = Limit,
    cursor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    return uploads.view(
        conn, index_id, q=q, start=start, end=end, status=status, limit=limit, offset=offset_of(cursor)
    )


@router.post("/imports/index/{index_id}/preview", response_model=s.BatchPreview)
def import_batch(index_id: str, body: s.BatchPreviewRequest, conn: sqlite3.Connection = Conn) -> dict:
    return uploads.preview_batch(
        conn,
        index_id,
        keys=body.keys,
        start=body.from_,
        end=body.to,
        skip_duplicates=body.skip_duplicates,
    )


@router.post("/imports/index/{index_id}/cancel", response_model=s.Cancelled)
def import_index_cancel(index_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return uploads.cancel(conn, index_id)


@router.post("/imports/{preview_id}/analyse-external", response_model=s.ExternalAnalysis)
def analyse_external(
    preview_id: str,
    body: s.ExternalRequest | None = None,
    dry_run: bool = False,
    conn: sqlite3.Connection = Conn,
) -> dict:
    choices = [_sent(c) for c in body.conversations] if body else None
    return importer.analyse_external(conn, preview_id, choices, dry_run=dry_run)


@router.post("/imports/confirm", response_model=s.ConfirmResult)
def import_confirm(body: s.ConfirmRequest, conn: sqlite3.Connection = Conn) -> dict:
    return importer.confirm(conn, body.preview_id, [_sent(c) for c in body.conversations])


@router.post("/imports/cancel", response_model=s.Cancelled)
def import_cancel(body: s.CancelRequest, conn: sqlite3.Connection = Conn) -> dict:
    return importer.cancel(conn, body.preview_id)


# --- conversations and findings --------------------------------------------------------------


@router.get("/conversations", response_model=s.Page[s.ConversationSummary])
def list_conversations(
    q: str | None = None,
    origin: str | None = None,
    model: str | None = None,
    subject: str | None = None,
    topic: str | None = None,
    project: str | None = None,
    start: str | None = From,
    end: str | None = To,
    limit: int = Limit,
    cursor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    found = conversations.listing(
        conn,
        q=q,
        origin=origin,
        model=model,
        subject=subject,
        topic=topic,
        project=project,
        start=start,
        end=end,
        limit=limit,
        offset=offset_of(cursor),
    )
    return _paged(found, cursor)


@router.get("/conversations/{conversation_id}", response_model=s.ConversationDetail)
def get_conversation(conversation_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return conversations.detail(conn, conversation_id)


@router.patch("/conversations/{conversation_id}", response_model=s.ConversationDetail)
def patch_conversation(
    conversation_id: str, body: s.ConversationPatch, conn: sqlite3.Connection = Conn
) -> dict:
    return conversations.update(conn, conversation_id, _sent(body))


@router.delete("/conversations/{conversation_id}", response_model=s.Removal)
def delete_conversation(conversation_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return conversations.delete(conn, conversation_id)


@router.get("/findings", response_model=s.Page[s.Finding])
def list_findings(
    kind: str | None = None,
    status: str | None = None,
    topic: str | None = None,
    start: str | None = From,
    end: str | None = To,
    limit: int = Limit,
    cursor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    found = conversations.findings(
        conn,
        kind=kind,
        status=status,
        topic=topic,
        start=start,
        end=end,
        limit=limit,
        offset=offset_of(cursor),
    )
    return _paged(found, cursor)


@router.post("/findings", response_model=s.Finding, status_code=201)
def create_finding(body: s.FindingCreate, conn: sqlite3.Connection = Conn) -> dict:
    return conversations.add_finding(conn, body.model_dump())


@router.patch("/findings/{finding_id}", response_model=s.Finding)
def patch_finding(finding_id: str, body: s.FindingPatch, conn: sqlite3.Connection = Conn) -> dict:
    return conversations.update_finding(conn, finding_id, _sent(body))


# --- knowledge -----------------------------------------------------------------------------


@router.get("/knowledge/domains", response_model=list[s.Domain])
def knowledge_domains(conn: sqlite3.Connection = Conn) -> list:
    return knowledge.domains(conn)


@router.get("/knowledge/concepts", response_model=s.Page[s.ConceptSummary])
def knowledge_concepts(
    domain: str | None = None,
    status: str | None = None,
    q: str | None = None,
    curriculum: bool = False,
    limit: int = Query(50, ge=1, le=500),  # there are more than 200 concepts
    cursor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    found = knowledge.list_concepts(conn, domain=domain, status=status, q=q, curriculum_only=curriculum)
    offset = offset_of(cursor)
    return page(found[offset : offset + limit], len(found), offset)


@router.post("/knowledge/concepts", response_model=s.ConceptDetail, status_code=201)
def create_concept(body: s.ConceptCreate, conn: sqlite3.Connection = Conn) -> dict:
    return knowledge.create_concept(conn, body.model_dump())


@router.get("/knowledge/concepts/{slug}", response_model=s.ConceptDetail)
def get_concept(slug: str, conn: sqlite3.Connection = Conn) -> dict:
    return knowledge.detail(conn, slug)


@router.patch("/knowledge/concepts/{slug}", response_model=s.ConceptDetail)
def patch_concept(slug: str, body: s.ConceptPatch, conn: sqlite3.Connection = Conn) -> dict:
    return knowledge.update(conn, slug, _sent(body))


@router.post("/knowledge/evidence", response_model=s.ConceptDetail, status_code=201)
def add_evidence(body: s.EvidenceCreate, conn: sqlite3.Connection = Conn) -> dict:
    return knowledge.add_evidence(conn, body.model_dump())


@router.get("/knowledge/gaps", response_model=list[s.Gap])
def knowledge_gaps(conn: sqlite3.Connection = Conn) -> list:
    return gaps.gaps(conn)


@router.get("/dependency", response_model=s.DependencyReport)
def dependency_report(
    start: str | None = From, end: str | None = To, conn: sqlite3.Connection = Conn
) -> dict:
    return dependency.report(conn, start, end)


# --- projects ------------------------------------------------------------------------------


@router.get("/projects", response_model=s.Page[s.Project])
def list_projects(
    q: str | None = None,
    status: str | None = None,
    limit: int = Limit,
    cursor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    return _paged(projects.listing(conn, q=q, status=status, limit=limit, offset=offset_of(cursor)), cursor)


@router.post("/projects", response_model=s.ProjectDetail, status_code=201)
def create_project(body: s.ProjectCreate, conn: sqlite3.Connection = Conn) -> dict:
    return projects.create(conn, body.model_dump())


@router.get("/projects/{project_id}", response_model=s.ProjectDetail)
def get_project(project_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return projects.detail(conn, project_id)


@router.patch("/projects/{project_id}", response_model=s.ProjectDetail)
def patch_project(project_id: str, body: s.ProjectPatch, conn: sqlite3.Connection = Conn) -> dict:
    return projects.update(conn, project_id, _sent(body))


@router.delete("/projects/{project_id}", response_model=s.Removal)
def delete_project(project_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return projects.delete(conn, project_id)


@router.post("/projects/{project_id}/events", response_model=s.ProjectDetail, status_code=201)
def add_event(project_id: str, body: s.EventCreate, conn: sqlite3.Connection = Conn) -> dict:
    return projects.add_event(conn, project_id, body.model_dump())


@router.patch("/projects/{project_id}/events/{event_id}", response_model=s.ProjectDetail)
def patch_event(project_id: str, event_id: str, body: s.EventPatch, conn: sqlite3.Connection = Conn) -> dict:
    return projects.update_event(conn, project_id, event_id, _sent(body))


@router.post("/projects/{project_id}/sync", response_model=s.JobAccepted, status_code=202)
def sync_project(project_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return projects.request_sync(conn, project_id)


# --- experiments (static paths come before `{experiment_id}`) --------------------------------


@router.get("/experiments", response_model=s.Page[s.ExperimentSummary])
def list_experiments(
    q: str | None = None,
    status: str | None = None,
    model: str | None = None,
    project: str | None = None,
    start: str | None = From,
    end: str | None = To,
    limit: int = Limit,
    cursor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    found = experiments.listing(
        conn,
        q=q,
        status=status,
        model=model,
        project=project,
        start=start,
        end=end,
        limit=limit,
        offset=offset_of(cursor),
    )
    return _paged(found, cursor)


@router.post("/experiments", response_model=s.Experiment, status_code=201)
def create_experiment(body: s.ExperimentCreate, conn: sqlite3.Connection = Conn) -> dict:
    return experiments.create(conn, body.model_dump(exclude_none=True))


@router.get("/experiments/compare", response_model=s.ExperimentComparison)
def compare_experiments(ids: str = "", conn: sqlite3.Connection = Conn) -> dict:
    return experiments.compare(conn, ids)


@router.get("/experiments/bests", response_model=list[s.ExperimentBest])
def experiment_bests(conn: sqlite3.Connection = Conn) -> list:
    return experiments.best_list(conn)


@router.get("/experiments/{experiment_id}", response_model=s.Experiment)
def get_experiment(experiment_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return experiments.detail(conn, experiment_id)


@router.patch("/experiments/{experiment_id}", response_model=s.Experiment)
def patch_experiment(experiment_id: str, body: s.ExperimentPatch, conn: sqlite3.Connection = Conn) -> dict:
    return experiments.update(conn, experiment_id, _sent(body))


@router.delete("/experiments/{experiment_id}", response_model=s.Removal)
def delete_experiment(experiment_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return experiments.delete(conn, experiment_id)


# --- library -------------------------------------------------------------------------------


@router.get("/resources", response_model=s.Page[s.Resource])
def list_resources(
    q: str | None = None,
    kind: str | None = None,
    read_status: str | None = None,
    tag: str | None = None,
    topic: str | None = None,
    start: str | None = From,
    end: str | None = To,
    limit: int = Limit,
    cursor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    found = library.listing(
        conn,
        q=q,
        kind=kind,
        read_status=read_status,
        tag=tag,
        topic=topic,
        start=start,
        end=end,
        limit=limit,
        offset=offset_of(cursor),
    )
    return _paged(found, cursor)


@router.post("/resources", response_model=s.Resource, status_code=201)
def create_resource(body: s.ResourceCreate, conn: sqlite3.Connection = Conn) -> dict:
    return library.create(conn, body.model_dump())


@router.patch("/resources/{resource_id}", response_model=s.Resource)
def patch_resource(resource_id: str, body: s.ResourcePatch, conn: sqlite3.Connection = Conn) -> dict:
    return library.update(conn, resource_id, _sent(body))


@router.delete("/resources/{resource_id}", response_model=s.Removal)
def delete_resource(resource_id: str, conn: sqlite3.Connection = Conn) -> dict:
    return library.delete(conn, resource_id)


# --- analytics and connections ----------------------------------------------------------------


@router.get("/analytics", response_model=s.Analytics)
def personal_analytics(
    period: Literal["week", "month", "quarter"] = "week",
    anchor: str | None = None,
    conn: sqlite3.Connection = Conn,
) -> dict:
    return analytics.analytics(conn, period, anchor)


@router.get("/connect/missed", response_model=list[s.MissedItem])
def connect_missed(period: Literal["week", "month"] = "week", conn: sqlite3.Connection = Conn) -> list:
    return connect.missed(conn, period)


@router.get("/connect/personalised", response_model=list[s.PersonalisedItem])
def connect_personalised(conn: sqlite3.Connection = Conn) -> list:
    return connect.personalised(conn)


@router.get("/connect/freshness", response_model=list[s.FreshnessItem])
def connect_freshness(conn: sqlite3.Connection = Conn) -> list:
    return connect.freshness(conn)
