"""Pydantic shapes for the personal endpoints (CONTRACT §8)."""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

ConceptStatus = Literal[
    "unexplored",
    "encountered",
    "explored",
    "understood",
    "applied",
    "implemented",
    "verified",
    "needs_attention",
]
EvidenceStrength = Literal["self_reported", "inferred", "demonstrated"]
ActivityKind = Literal[
    "worked",
    "researched",
    "studied",
    "built",
    "experimented",
    "problem",
    "solved",
    "decision",
    "concept",
    "unfinished",
]
Origin = Literal["chatgpt", "claude", "gemini", "other", "unknown"]
Role = Literal["user", "assistant", "unknown"]
FindingKind = Literal[
    "topic",
    "question",
    "concept_mention",
    "new_concept",
    "familiar_concept",
    "struggle",
    "repeated_question",
    "misunderstanding",
    "research",
    "decision",
    "project",
    "idea",
    "unanswered_question",
    "delegated_task",
    "independent_insight",
    "accepted_without_question",
    "questioned_suggestion",
    "verified_suggestion",
    "follow_up",
    "prompt_transfer",
]
Delegation = Literal["research", "planning", "coding", "debugging", "writing", "other"]
FindingStatus = Literal["proposed", "confirmed", "edited", "rejected"]
Confidence = Literal["low", "medium", "high"]
AiAssisted = Literal["none", "some", "most", "unknown"]
MissedStatus = Literal[
    "already_explored",
    "already_researched",
    "partially_explored",
    "aware_not_investigated",
    "unexplored",
    "missed",
]
PersonalisedKind = Literal[
    "affects_project",
    "replacement_model",
    "better_infrastructure",
    "cheaper_api",
    "related_problem",
    "relevant_to_experiment",
    "answers_question",
    "affects_startup",
    "outside_interests",
]
FreshnessKind = Literal[
    "model_updated",
    "limitation_fixed",
    "faster_implementation",
    "price_dropped",
    "paper_superseded",
    "repo_release",
]
GapKind = Literal[
    "frequent_not_understood",
    "missing_math_foundation",
    "missing_prerequisite",
    "advanced_without_fundamentals",
    "shallow_area",
    "strong_area",
    "stale_topic",
    "repeated_asking",
    "industry_never_encountered",
    "practice_theory_mismatch",
]
ProjectStatus = Literal["active", "completed", "abandoned", "idea"]
EventKind = Literal[
    "decision",
    "problem",
    "pending_decision",
    "experiment",
    "note",
    "commit",
    "status_change",
    "milestone",
]
ExperimentStatus = Literal["success", "failed", "partial"]
ResourceKind = Literal[
    "paper",
    "tweet",
    "reddit",
    "repo",
    "article",
    "video",
    "course",
    "book",
    "note",
    "conversation",
    "idea",
    "bookmark",
]
ReadStatus = Literal["unread", "reading", "read"]
Importance = Literal["core", "useful", "advanced"]

T = TypeVar("T")


class Shape(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class Page(Shape, Generic[T]):
    items: list[T]
    next_cursor: str | None = None
    total: int | None = None


class Removal(Shape):
    deleted: bool
    affected: dict[str, int] = Field(default_factory=dict)


class JobAccepted(Shape):
    job_id: str


class Marks(Shape):
    saved: bool = False
    seen_at: str | None = None
    explored_at: str | None = None
    hidden: bool = False


class ConceptRef(Shape):
    slug: str
    name: str
    domain: str
    status: ConceptStatus


class EntityRef(Shape):
    type: str
    id: str
    title: str
    route: str


class NamedRef(Shape):
    id: str
    name: str


class DevelopmentSummary(Shape):
    id: str
    kind: str
    subkinds: list[str] = Field(default_factory=list)
    title: str
    summary: str | None = None
    published_at: str | None = None
    first_seen_at: str
    last_updated_at: str
    primary_url: str
    primary_source: str
    source_count: int
    independent_source_count: int
    evidence: str
    evidence_label: str
    global_score: int
    personal_score: int
    global_level: Literal["high", "medium", "low"]
    personal_level: Literal["high", "medium", "low"]
    top_reasons: list[str] = Field(default_factory=list)
    concepts: list[ConceptRef] = Field(default_factory=list)
    companies: list[NamedRef] = Field(default_factory=list)
    models: list[NamedRef] = Field(default_factory=list)
    marks: Marks = Field(default_factory=Marks)
    is_new_since_visit: bool = False
    is_breaking: bool = False
    watch_only: bool = False
    sentiment: Literal["positive", "mixed", "negative", "unknown"] = "unknown"


# --- activity ---------------------------------------------------------------


class Activity(Shape):
    id: str
    day: str
    kind: ActivityKind
    title: str
    details: str | None = None
    minutes: int | None = None
    project: NamedRef | None = None
    concepts: list[ConceptRef] = Field(default_factory=list)
    source: Literal["manual", "conversation", "project", "experiment", "resource"]
    source_ref: EntityRef | None = None
    ai_assisted: AiAssisted = "unknown"
    state: Literal["open", "done"] | None = None
    created_at: str
    updated_at: str


class ActivityCreate(Shape):
    day: str | None = None
    kind: ActivityKind
    title: str = Field(min_length=1, max_length=200)
    details: str | None = Field(default=None, max_length=5000)
    minutes: int | None = Field(default=None, ge=0, le=1440)
    project_id: str | None = None
    concepts: list[str] | None = None
    ai_assisted: AiAssisted = "unknown"
    state: Literal["open", "done"] | None = None


class ActivityPatch(Shape):
    day: str | None = None
    kind: ActivityKind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    details: str | None = Field(default=None, max_length=5000)
    minutes: int | None = Field(default=None, ge=0, le=1440)
    project_id: str | None = None
    concepts: list[str] | None = None
    ai_assisted: AiAssisted | None = None
    state: Literal["open", "done"] | None = None


class HeatmapDay(Shape):
    day: str
    count: int
    minutes: int
    level: Literal[0, 1, 2, 3, 4]
    kinds: dict[str, int] = Field(default_factory=dict)


class HistoryTotals(Shape):
    count: int
    minutes: int
    by_kind: dict[str, int] = Field(default_factory=dict)
    active_days: int
    inactive_days: int
    days: int


class HistoryBucket(Shape):
    from_: str = Field(alias="from")
    to: str
    count: int
    minutes: int
    by_kind: dict[str, int] = Field(default_factory=dict)


class ActivityHistory(Shape):
    period: Literal["day", "week", "month"]
    from_: str = Field(alias="from")
    to: str
    totals: HistoryTotals
    buckets: list[HistoryBucket] = Field(default_factory=list)
    items: list[Activity] = Field(default_factory=list)


# --- conversations -----------------------------------------------------------


class Turn(Shape):
    idx: int
    role: Role
    text: str


class Redaction(Shape):
    id: str
    turn_idx: int
    kind: Literal["api_key", "secret", "email", "phone", "url_token", "card", "custom"]
    start: int
    end: int
    replacement: str


class Finding(Shape):
    id: str
    conversation_id: str | None = None
    kind: FindingKind
    text: str
    concept: ConceptRef | None = None
    turn_idxs: list[int] = Field(default_factory=list)
    confidence: Confidence
    status: FindingStatus
    delegation: Delegation | None = None
    basis: str
    created_at: str


class Duplicate(Shape):
    status: Literal["new", "duplicate", "revision"]
    existing_id: str | None = None


class PreviewConversation(Shape):
    key: str | None = None  # set when the preview came from an uploaded export
    temp_id: str
    origin: Origin
    model: str | None = None
    title: str
    external_id: str | None = None
    started_at: str | None = None
    turns: list[Turn]
    redactions: list[Redaction] = Field(default_factory=list)
    needs_role_review: bool = False
    duplicate: Duplicate
    subject: str | None = None
    concepts: list[ConceptRef] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


class ImportPreview(Shape):
    preview_id: str
    expires_at: str
    conversations: list[PreviewConversation]
    warnings: list[str] = Field(default_factory=list)


class ImportFile(Shape):
    name: str = Field(max_length=255)
    content: str
    encoding: Literal["text", "base64"] = "text"


class PreviewRequest(Shape):
    text: str | None = None
    files: list[ImportFile] | None = None
    origin: Origin | None = None
    model: str | None = Field(default=None, max_length=100)


class IndexedConversation(Shape):
    key: str
    title: str
    started_at: str | None = None
    updated_at: str | None = None
    model: str | None = None
    turn_count: int
    duplicate: Duplicate
    state: Literal["pending", "imported", "skipped"]


class ImportIndex(Shape):
    index_id: str
    expires_at: str
    file_name: str
    origin: Origin
    total: int
    new: int
    duplicates: int
    revisions: int
    matched: int
    next_cursor: str | None = None
    conversations: list[IndexedConversation]
    warnings: list[str] = Field(default_factory=list)


class BatchPreviewRequest(Shape):
    keys: list[str] | None = Field(default=None, max_length=5000)
    from_: str | None = Field(default=None, alias="from")
    to: str | None = None
    skip_duplicates: bool = True


class BatchPreview(ImportPreview):
    index_id: str
    matched: int
    remaining: int
    skipped_duplicates: int
    index_closed: bool


class CustomRedaction(Shape):
    turn_idx: int = Field(ge=0)
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class RedactionChoices(Shape):
    accept: list[str] = Field(default_factory=list)
    custom: list[CustomRedaction] = Field(default_factory=list)


class FindingChoice(Shape):
    id: str
    include: bool = True
    kind: FindingKind | None = None
    text: str | None = Field(default=None, max_length=1000)
    concept_slug: str | None = None
    turn_idxs: list[int] | None = None  # only used for findings the owner adds


class FindingCreate(Shape):
    conversation_id: str
    kind: FindingKind
    text: str = Field(min_length=1, max_length=1000)
    concept_slug: str | None = None
    turn_idxs: list[int] = Field(default_factory=list, max_length=100)


class ConfirmConversation(Shape):
    temp_id: str
    include: bool = True
    origin: Origin | None = None
    model: str | None = Field(default=None, max_length=100)
    title: str | None = Field(default=None, max_length=200)
    project_id: str | None = None
    roles: dict[int, Role] = Field(default_factory=dict)
    redactions: RedactionChoices | None = None
    findings: list[FindingChoice] | None = None


class ConfirmRequest(Shape):
    preview_id: str
    conversations: list[ConfirmConversation]


class ExternalRequest(Shape):
    """Optional: the owner's redaction and include choices, applied before anything is sent."""

    conversations: list[ConfirmConversation] = Field(default_factory=list)


class ConfirmResult(Shape):
    created: list[str] = Field(default_factory=list)
    duplicates: list[str] = Field(default_factory=list)
    revisions: list[str] = Field(default_factory=list)


class CancelRequest(Shape):
    preview_id: str


class Cancelled(Shape):
    cancelled: bool


class ExternalAnalysis(Shape):
    payload: dict
    cost_usd: float | None = None
    preview: ImportPreview


class ConversationSummary(Shape):
    id: str
    origin: Origin
    model: str | None = None
    title: str
    started_at: str | None = None
    imported_at: str
    turn_count: int
    subject: str | None = None
    concepts: list[ConceptRef] = Field(default_factory=list)
    finding_counts: dict[str, int] = Field(default_factory=dict)
    project: NamedRef | None = None


class Revision(Shape):
    id: str
    imported_at: str


class ConversationDetail(ConversationSummary):
    turns: list[Turn] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    revisions: list[Revision] = Field(default_factory=list)


class ConversationPatch(Shape):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    origin: Origin | None = None
    model: str | None = Field(default=None, max_length=100)
    subject: str | None = None
    project_id: str | None = None


class FindingPatch(Shape):
    kind: FindingKind | None = None
    text: str | None = Field(default=None, min_length=1, max_length=1000)
    concept_slug: str | None = None
    status: FindingStatus | None = None
    delegation: Delegation | None = None


# --- knowledge ---------------------------------------------------------------


class EvidenceCounts(Shape):
    self_reported: int = 0
    inferred: int = 0
    demonstrated: int = 0


class ConceptSummary(Shape):
    slug: str
    name: str
    domain: str
    parent: str | None = None
    status: ConceptStatus
    status_source: Literal["derived", "owner"]
    evidence_counts: EvidenceCounts
    mentions: int
    questions: int
    confusions: int
    last_seen_at: str | None = None
    in_curriculum: bool
    importance: Importance
    prerequisite_slugs: list[str] = Field(default_factory=list)


class EvidenceItem(Shape):
    id: str
    strength: EvidenceStrength
    kind: str
    at: str
    note: str | None = None
    source: EntityRef | None = None


class ConceptDetail(ConceptSummary):
    description: str | None = None
    aliases: list[str] = Field(default_factory=list)
    prerequisites: list[ConceptRef] = Field(default_factory=list)
    dependents: list[ConceptRef] = Field(default_factory=list)
    children: list[ConceptRef] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    status_explanation: list[str] = Field(default_factory=list)
    open_questions: list[Finding] = Field(default_factory=list)
    related_developments: list[DevelopmentSummary] = Field(default_factory=list)


class SelfReport(Shape):
    understood: bool
    note: str | None = Field(default=None, max_length=1000)


class ConceptPatch(Shape):
    owner_status: ConceptStatus | None = None
    self_report: SelfReport | None = None
    in_curriculum: bool | None = None


class ConceptCreate(Shape):
    name: str = Field(min_length=2, max_length=80)
    domain: str
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)
    parent: str | None = None
    aliases: list[str] = Field(default_factory=list)
    description: str | None = Field(default=None, max_length=300)
    importance: Importance = "useful"
    in_curriculum: bool = False


class EvidenceCreate(Shape):
    slug: str
    strength: EvidenceStrength
    kind: str = Field(min_length=1, max_length=40)
    note: str | None = Field(default=None, max_length=1000)
    source_type: str | None = Field(default=None, max_length=40)
    source_id: str | None = Field(default=None, max_length=200)


class Demonstrated(Shape):
    count: int
    of: int


class Domain(Shape):
    id: str
    name: str
    concept_count: int
    by_status: dict[str, int]
    demonstrated: Demonstrated
    last_activity_at: str | None = None


class GapNumber(Shape):
    label: str
    value: float
    unit: str | None = None
    basis: str


class Gap(Shape):
    id: str
    kind: GapKind
    concept: ConceptRef | None = None
    domain: str | None = None
    title: str
    sentence: str
    numbers: list[GapNumber] = Field(default_factory=list)
    blocks: list[EntityRef] = Field(default_factory=list)
    evidence: list[EntityRef] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)  # set while few conversations are imported


# --- AI dependency -------------------------------------------------------------


class ModelUse(Shape):
    origin: Origin
    model: str | None = None
    conversations: int
    purposes: dict[str, int] = Field(default_factory=dict)


class DependencyWeek(Shape):
    week: str
    conversations: int
    delegated: int
    independent: int
    assisted_activities: int
    independent_activities: int
    independent_share: float | None = None


class Suggestions(Shape):
    questioned: int
    verified: int
    accepted_directly: int
    of: int


class PromptTransfer(Shape):
    from_: str = Field(alias="from")
    to: str
    count: int
    examples: list[EntityRef] = Field(default_factory=list)


class AiHeavyProject(Shape):
    project: NamedRef
    ai_share: float | None = None
    basis: str
    owner_value: float | None = None


class DependencyReport(Shape):
    from_: str = Field(alias="from")
    to: str
    conversations: int
    caveats: list[str] = Field(default_factory=list)
    by_model: list[ModelUse] = Field(default_factory=list)
    by_week: list[DependencyWeek] = Field(default_factory=list)
    delegated: dict[str, int] = Field(default_factory=dict)
    independent_decisions: int
    suggestions: Suggestions
    prompt_transfers: list[PromptTransfer] = Field(default_factory=list)
    ai_heavy_projects: list[AiHeavyProject] = Field(default_factory=list)


# --- connections ---------------------------------------------------------------


class MissedItem(Shape):
    development: DevelopmentSummary
    your_status: MissedStatus
    status_label: str
    reason: str


class PersonalisedItem(Shape):
    development: DevelopmentSummary
    kind: PersonalisedKind
    reason: str
    link: EntityRef | None = None


class ContextRef(EntityRef):
    at: str | None = None


class FreshnessItem(Shape):
    id: str
    kind: FreshnessKind
    title: str
    detail: str
    your_context: ContextRef
    development: DevelopmentSummary | None = None
    detected_at: str


# --- projects ----------------------------------------------------------------


class AiShare(Shape):
    estimate: float | None = None
    basis: str
    owner_value: float | None = None


class Project(Shape):
    id: str
    name: str
    status: ProjectStatus
    stage: str | None = None
    description: str | None = None
    technologies: list[str] = Field(default_factory=list)
    repos: list[str] = Field(default_factory=list)
    started_at: str | None = None
    last_activity_at: str | None = None
    ai_share: AiShare
    concepts: list[ConceptRef] = Field(default_factory=list)
    pending_decisions: int = 0
    open_problems: int = 0
    experiments: int = 0


class ProjectEvent(Shape):
    id: str
    at: str
    kind: str
    title: str
    details: str | None = None
    state: str | None = None


class Commit(Shape):
    repo: str
    sha: str
    message: str
    author: str | None = None
    committed_at: str
    url: str


class HistoryEntry(Shape):
    at: str
    change: str


class ExperimentSummary(Shape):
    id: str
    title: str
    run_at: str | None = None
    status: ExperimentStatus
    model_name: str | None = None
    gpu: str | None = None
    engine: str | None = None
    aggregate_tps: float | None = None
    ttft_ms: float | None = None
    cost_per_million_tokens: float | None = None
    personal_bests: list[str] = Field(default_factory=list)


class ProjectDetail(Project):
    events: list[ProjectEvent] = Field(default_factory=list)
    commits: list[Commit] = Field(default_factory=list)
    experiments_list: list[ExperimentSummary] = Field(default_factory=list)
    conversations: list[ConversationSummary] = Field(default_factory=list)
    affecting: list[PersonalisedItem] = Field(default_factory=list)
    history: list[HistoryEntry] = Field(default_factory=list)


class ProjectCreate(Shape):
    name: str = Field(min_length=1, max_length=120)
    status: ProjectStatus = "active"
    stage: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    technologies: list[str] = Field(default_factory=list, max_length=50)
    repos: list[str] = Field(default_factory=list, max_length=20)
    started_at: str | None = None
    ai_share_owner: float | None = Field(default=None, ge=0, le=1)


class ProjectPatch(Shape):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    status: ProjectStatus | None = None
    stage: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    technologies: list[str] | None = Field(default=None, max_length=50)
    repos: list[str] | None = Field(default=None, max_length=20)
    started_at: str | None = None
    ai_share_owner: float | None = Field(default=None, ge=0, le=1)


class EventCreate(Shape):
    kind: EventKind
    title: str = Field(min_length=1, max_length=300)
    details: str | None = Field(default=None, max_length=5000)
    at: str | None = None
    ref: str | None = Field(default=None, max_length=500)
    state: Literal["open", "done"] | None = None


class EventPatch(Shape):
    kind: EventKind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    details: str | None = Field(default=None, max_length=5000)
    at: str | None = None
    state: Literal["open", "done"] | None = None


# --- experiments ---------------------------------------------------------------


class SpecDecoding(Shape):
    method: str | None = Field(default=None, max_length=80)
    draft_model: str | None = Field(default=None, max_length=200)
    num_speculative_tokens: int | None = Field(default=None, ge=0, le=1000)
    acceptance_rate: float | None = Field(default=None, ge=0, le=1)


class CostStep(Shape):
    label: str
    value: float | None = None
    unit: str


class CostFormula(Shape):
    formula: str
    steps: list[CostStep]


class Experiment(ExperimentSummary):
    project: NamedRef | None = None
    failure_reason: str | None = None
    model_version: str | None = None
    gpu_count: int | None = None
    gpu_memory_gb: float | None = None
    engine_version: str | None = None
    quantisation: str | None = None
    context_length: int | None = None
    concurrency: int | None = None
    prefill_tps: float | None = None
    decode_tps: float | None = None
    memory_used_gb: float | None = None
    spec_decoding: SpecDecoding | None = None
    hourly_cost_usd: float | None = None
    cost_formula: CostFormula | None = None
    config_text: str | None = None
    results_text: str | None = None
    notes: str | None = None
    previous: ExperimentSummary | None = None


class ExperimentFields(Shape):
    project_id: str | None = None
    run_at: str | None = None
    failure_reason: str | None = Field(default=None, max_length=2000)
    model_name: str | None = Field(default=None, max_length=200)
    model_version: str | None = Field(default=None, max_length=100)
    gpu: str | None = Field(default=None, max_length=100)
    gpu_count: int | None = Field(default=None, ge=1, le=4096)
    gpu_memory_gb: float | None = Field(default=None, gt=0, le=10000)
    engine: str | None = Field(default=None, max_length=100)
    engine_version: str | None = Field(default=None, max_length=100)
    quantisation: str | None = Field(default=None, max_length=100)
    context_length: int | None = Field(default=None, ge=1, le=100_000_000)
    concurrency: int | None = Field(default=None, ge=1, le=1_000_000)
    prefill_tps: float | None = Field(default=None, gt=0)
    decode_tps: float | None = Field(default=None, gt=0)
    aggregate_tps: float | None = Field(default=None, gt=0)
    ttft_ms: float | None = Field(default=None, gt=0)
    memory_used_gb: float | None = Field(default=None, gt=0)
    spec_decoding: SpecDecoding | None = None
    hourly_cost_usd: float | None = Field(default=None, ge=0)
    config_text: str | None = Field(default=None, max_length=20000)
    results_text: str | None = Field(default=None, max_length=20000)
    notes: str | None = Field(default=None, max_length=5000)


class ExperimentCreate(ExperimentFields):
    title: str = Field(min_length=1, max_length=200)
    status: ExperimentStatus = "success"


class ExperimentPatch(ExperimentFields):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: ExperimentStatus | None = None


class ComparisonMetric(Shape):
    name: str
    unit: str
    higher_is_better: bool
    values: list[float | None]
    best_index: int | None = None


class ComparisonDifference(Shape):
    field: str
    values: list[str | float | None]


class ExperimentComparison(Shape):
    experiments: list[ExperimentSummary]
    metrics: list[ComparisonMetric]
    differences: list[ComparisonDifference]
    comparable: bool
    warnings: list[str] = Field(default_factory=list)


class BestGroup(Shape):
    model_name: str
    gpu: str
    engine: str


class ExperimentBest(Shape):
    metric: str
    unit: str
    higher_is_better: bool
    group: BestGroup
    value: float
    runs: int
    experiment: ExperimentSummary


# --- library -------------------------------------------------------------------


class ReadEvent(Shape):
    at: str
    status: ReadStatus


class Resource(Shape):
    id: str
    kind: ResourceKind
    title: str
    url: str | None = None
    author: str | None = None
    saved_at: str
    read_status: ReadStatus
    read_at: str | None = None
    annotations: str | None = None
    tags: list[str] = Field(default_factory=list)
    auto_tags: list[str] = Field(default_factory=list)
    concepts: list[ConceptRef] = Field(default_factory=list)
    progress: float | None = None
    development_id: str | None = None
    conversation_id: str | None = None
    read_history: list[ReadEvent] = Field(default_factory=list)


class ResourceCreate(Shape):
    kind: ResourceKind
    title: str | None = Field(default=None, max_length=300)
    url: str | None = Field(default=None, max_length=2000)
    author: str | None = Field(default=None, max_length=200)
    annotations: str | None = Field(default=None, max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=30)
    read_status: ReadStatus = "unread"
    progress: float | None = Field(default=None, ge=0, le=1)
    development_id: str | None = None
    conversation_id: str | None = None


class ResourcePatch(Shape):
    kind: ResourceKind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    url: str | None = Field(default=None, max_length=2000)
    author: str | None = Field(default=None, max_length=200)
    annotations: str | None = Field(default=None, max_length=20000)
    tags: list[str] | None = Field(default=None, max_length=30)
    auto_tags: list[str] | None = Field(default=None, max_length=30)
    read_status: ReadStatus | None = None
    progress: float | None = Field(default=None, ge=0, le=1)


# --- analytics ----------------------------------------------------------------


class TopicCount(Shape):
    concept: ConceptRef
    count: int
    previous: int


class NameCount(Shape):
    name: str
    count: int
    previous: int


class TopModel(Shape):
    model: str
    origin: Origin
    conversations: int
    previous: int


class CommonQuestion(Shape):
    text: str
    count: int
    concept: ConceptRef | None = None


class ActiveProject(Shape):
    project: NamedRef
    activities: int


class StrongDomain(Shape):
    domain: str
    demonstrated: int
    of: int


class UnexploredDomain(Shape):
    domain: str
    unexplored: int
    of: int


class DomainGrowth(Shape):
    domain: str
    before: dict[str, int]
    after: dict[str, int]


class InterestDelta(Shape):
    concept: ConceptRef
    delta: int


class Interests(Shape):
    rising: list[InterestDelta] = Field(default_factory=list)
    falling: list[InterestDelta] = Field(default_factory=list)


class Consistency(Shape):
    active_days: int
    days: int


class PracticalTheoretical(Shape):
    practical: int
    theoretical: int


class AssistedIndependent(Shape):
    assisted: int
    independent: int
    unknown: int


class Curriculum(Shape):
    selected: int
    explored_or_above: int
    demonstrated: int


class Milestone(Shape):
    at: str
    title: str
    ref: EntityRef | None = None


class Analytics(Shape):
    period: Literal["week", "month", "quarter"]
    from_: str = Field(alias="from")
    to: str
    previous_from: str
    previous_to: str
    top_topics: list[TopicCount] = Field(default_factory=list)
    top_technologies: list[NameCount] = Field(default_factory=list)
    top_models: list[TopModel] = Field(default_factory=list)
    common_questions: list[CommonQuestion] = Field(default_factory=list)
    active_projects: list[ActiveProject] = Field(default_factory=list)
    strongest_domains: list[StrongDomain] = Field(default_factory=list)
    least_explored: list[UnexploredDomain] = Field(default_factory=list)
    growth_by_domain: list[DomainGrowth] = Field(default_factory=list)
    interests: Interests = Field(default_factory=Interests)
    research_consistency: Consistency
    practical_vs_theoretical: PracticalTheoretical
    assisted_vs_independent: AssistedIndependent
    curriculum: Curriculum
    milestones: list[Milestone] = Field(default_factory=list)


class ExperimentList(Page[ExperimentSummary]):
    pass
