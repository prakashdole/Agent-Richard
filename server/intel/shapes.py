"""Pydantic shapes for the system and intelligence endpoints (CONTRACT §8).

Shapes that both halves use (DevelopmentSummary, EntityRef, Page, the personal parts of
Home) are imported from Worker C's schemas so OpenAPI has one definition of each.
"""

from __future__ import annotations

from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from server.personal.schemas import (
    Activity,
    ActivityHistory,
    ConceptRef,
    DevelopmentSummary,
    EntityRef,
    FreshnessItem,
    HeatmapDay,
    JobAccepted,
    Marks,
    MissedItem,
    NamedRef,
    Page,
    PersonalisedItem,
)

__all__ = ["DevelopmentSummary", "EntityRef", "JobAccepted", "Marks", "Page"]

T = TypeVar("T")
DevelopmentKind = Literal[
    "model_release",
    "capability",
    "paper",
    "technology",
    "benchmark",
    "hardware",
    "inference",
    "repo",
    "product",
    "industry",
    "pricing",
    "social",
    "other",
]
EvidenceClass = Literal["independent_test", "author_report", "demo_only", "disputed", "unverified", "rumour"]
NumberKind = Literal["measured", "reported", "calculated", "estimated", "sample"]
Level = Literal["high", "medium", "low"]


class Shape(BaseModel):
    model_config = ConfigDict(populate_by_name=True, protected_namespaces=())


class Items(Shape, Generic[T]):
    items: list[T]


# --- platform -----------------------------------------------------------------


class Health(Shape):
    status: Literal["ok"]
    version: str
    workspace: Literal["owner", "sample"]
    offline: bool
    background: bool
    now: str
    database: Literal["ok"]


class Visit(Shape):
    previous_visit_at: str | None
    visit_at: str


class ProviderModels(Shape):
    conversation: str | None
    paper: str | None


class ProviderRates(Shape):
    input_per_m: float | None
    output_per_m: float | None
    checked_on: str | None


class Fireworks(Shape):
    configured: bool
    enabled: bool
    models: ProviderModels
    rates: ProviderRates
    monthly_cap_usd: float
    spent_this_month_usd: float
    unknown_charges: int
    missing: list[str] = Field(default_factory=list)


class XRates(Shape):
    usd_per_post_read: float | None
    checked_on: str | None


class XProvider(Shape):
    configured: bool
    enabled: bool
    rates: XRates
    monthly_cap_usd: float
    spent_this_month_usd: float
    unknown_charges: int
    missing: list[str] = Field(default_factory=list)
    queries: int
    max_usd_per_refresh: float | None


class Providers(Shape):
    fireworks: Fireworks
    x: XProvider


class XState(Shape):
    configured: bool
    enabled: bool


class RedditState(Shape):
    mode: Literal["rss", "oauth", "off"]
    configured: bool


class Social(Shape):
    x: XState
    reddit: RedditState


class Startup(Shape):
    name: str = ""
    focus: list[str] = Field(default_factory=list)


class BriefingWeights(Shape):
    global_: float = Field(alias="global")
    personal: float


class Settings(Shape):
    timezone: str
    display_name: str
    interests: list[str]
    followed_topics: list[str]
    muted_sources: list[str]
    ranking_weights: dict[str, float]
    briefing_weights: BriefingWeights
    refresh_interval_minutes: int
    background_updates: bool
    curriculum: list[str]
    startup: Startup
    used_models: list[str]
    used_providers: list[str]
    external_processing: bool
    openreview_venue: str | None
    x_queries: list[str]
    workspace: Literal["owner", "sample"]
    providers: Providers
    social: Social


class SearchHit(Shape):
    entity_type: str
    entity_id: str
    title: str
    snippet: str
    day: str | None
    route: str


class SourceError(Shape):
    code: str
    message: str


class SourceStatus(Shape):
    id: str
    name: str
    kind: str
    category: str
    platform: str
    url: str
    enabled: bool
    requires_key: bool
    configured: bool
    muted: bool
    state: Literal["ok", "stale", "failing", "disabled", "not_configured", "never_run", "running", "blocked"]
    reason: str | None = None
    interval_minutes: int
    last_success_at: str | None
    last_attempt_at: str | None
    next_attempt_at: str | None
    last_error: SourceError | None
    item_count: int
    items_last_24h: int


class SourcePatch(Shape):
    enabled: bool | None = None
    muted: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=15, le=10080)


class Job(Shape):
    id: str
    kind: str
    state: Literal["queued", "running", "succeeded", "retryable", "failed", "cancelled"]
    attempts: int
    created_at: str
    updated_at: str
    error: SourceError | None
    progress: str | None


class UsageEntry(Shape):
    id: str
    provider: str
    model: str | None
    task: str | None
    input_tokens: int | None
    output_tokens: int | None
    reserved_usd: float
    actual_usd: float | None
    unknown_cost: bool
    created_at: str
    posts_read: int | None = None


class ProviderUsage(Shape):
    spent_usd: float
    monthly_cap_usd: float
    remaining_usd: float
    unknown_charges: int


class UsageSource(Shape):
    source_id: str
    name: str
    requests_today: int
    last_attempt_at: str | None


class Usage(Shape):
    month: str
    spent_usd: float
    unknown_charges: int
    monthly_cap_usd: float
    remaining_usd: float
    providers: dict[str, ProviderUsage]
    entries: list[UsageEntry]
    sources: list[UsageSource]


class Alert(Shape):
    id: str
    kind: str
    title: str
    body: str | None
    ref: EntityRef | None
    created_at: str
    seen_at: str | None


class SeenCount(Shape):
    seen: int


class MarkRequest(Shape):
    entity_type: str = Field(pattern=r"^[a-z_]{1,40}$")
    entity_id: str = Field(min_length=1, max_length=200)
    saved: bool | None = None
    seen: bool | None = None
    explored: bool | None = None
    hidden: bool | None = None


class Note(Shape):
    id: str
    entity_type: str
    entity_id: str
    body: str
    created_at: str
    updated_at: str


class NoteCreate(Shape):
    entity_type: str = Field(pattern=r"^[a-z_]{1,40}$")
    entity_id: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)


class NotePatch(Shape):
    body: str = Field(min_length=1, max_length=20000)


class Deleted(Shape):
    deleted: bool


class ExportDocument(Shape):
    format: Literal["richard-export"]
    version: int
    exported_at: str
    workspace: Literal["owner", "sample"]
    tables: dict[str, list[dict[str, Any]]]


class ExportRequest(Shape):
    passphrase: str = Field(min_length=12, max_length=200)


class Archive(Shape):
    format: Literal["richard-archive"]
    version: int
    salt: str
    nonce: str
    body: str


class RestoreRequest(Shape):
    archive: Archive
    passphrase: str = Field(min_length=1, max_length=200)
    confirm: str


class Affected(Shape):
    affected: dict[str, int]


DeleteScope = Literal[
    "all",
    "intel",
    "personal",
    "conversations",
    "activities",
    "projects",
    "experiments",
    "resources",
    "knowledge",
]


class DeleteRequest(Shape):
    scope: DeleteScope
    confirm: str


# --- intelligence ---------------------------------------------------------------


class Factor(Shape):
    name: str
    value: float
    reasons: list[str]


class Claim(Shape):
    id: str
    assertion: str
    conditions: list[str]
    scope: str | None
    evidence: EvidenceClass
    source_item_id: str | None
    counterevidence: str | None
    unknowns: list[str]


class DevelopmentSource(Shape):
    item_id: str
    source_id: str
    source_name: str
    platform: str
    url: str
    title: str
    author: str | None
    published_at: str | None
    fetched_at: str
    role: Literal["origin", "repost", "replication", "disagreement", "update", "coverage"]
    independent: bool
    suggested: bool = False
    merge_basis: str | None = None


class VersionEntry(Shape):
    at: str
    change: str


class Note_(Shape):
    id: str
    body: str
    created_at: str
    updated_at: str


class PersonalLink(Shape):
    kind: Literal["project", "experiment", "concept", "question", "conversation", "resource"]
    ref: EntityRef
    reason: str


class DevelopmentDetail(DevelopmentSummary):
    factors: list[Factor]
    weights: dict[str, float]
    claims: list[Claim]
    sources: list[DevelopmentSource]
    versions: list[VersionEntry]
    related: list[DevelopmentSummary]
    notes: list[Note_]
    personal_links: list[PersonalLink]
    credibility_reason: str = ""
    sentiment: Literal["positive", "mixed", "negative", "unknown"] = "unknown"
    can_undo: bool = False


class MergeRequest(Shape):
    ids: list[str] = Field(min_length=2, max_length=20)


class SplitRequest(Shape):
    item_ids: list[str] = Field(min_length=1, max_length=100)


class ManualRequest(Shape):
    url: str = Field(min_length=8, max_length=2000)
    title: str | None = Field(default=None, max_length=300)
    excerpt: str | None = Field(default=None, max_length=5000)
    note: str | None = Field(default=None, max_length=5000)
    kind: DevelopmentKind | None = None


class Fact(Shape, Generic[T]):
    value: T | None = None
    kind: NumberKind | None = None
    source_url: str | None = None
    source_name: str | None = None
    retrieved_at: str | None = None


class ModelSummary(Shape):
    id: str
    name: str
    developer: str | None
    release_date: str | None
    categories: list[str]
    open_weights: bool | None
    architecture: str | None
    context_input_tokens: int | None
    input_per_m: float | None
    output_per_m: float | None
    development_id: str | None
    is_new_since_visit: bool
    community: bool


class CapabilityFlags(Shape):
    text: Fact[bool]
    vision: Fact[bool]
    audio: Fact[bool]
    tools: Fact[bool]
    reasoning: Fact[bool]


class Speed(Shape):
    tps: Fact[float]
    ttft_ms: Fact[float]
    latency_ms: Fact[float]


class Pricing(Shape):
    input_per_m: Fact[float]
    output_per_m: Fact[float]
    cached_input_per_m: Fact[float]
    batch: Fact[str]


class Deployment(Shape):
    vram_gb: Fact[float]
    engines: Fact[list[str]]


class Availability(Shape):
    api: Fact[bool]
    weights_url: Fact[str]
    license: Fact[str]


class PricePoint(Shape):
    id: str
    model_id: str | None
    model_name: str | None
    provider: str
    kind: Literal[
        "input",
        "output",
        "cached_input",
        "batch_input",
        "batch_output",
        "gpu_hour",
        "subscription",
        "serverless",
    ]
    price: float
    currency: Literal["USD"]
    unit: Literal["per_1m_tokens", "per_hour", "per_month"]
    gpu: str | None
    observed_at: str
    source_url: str
    source_name: str


class Benchmark(Shape):
    id: str
    name: str
    category: Literal[
        "coding",
        "math",
        "reasoning",
        "knowledge",
        "agents",
        "vision",
        "long_context",
        "instruction",
        "preference",
        "efficiency",
    ]
    unit: str
    higher_is_better: bool
    url: str | None
    contamination_note: str | None


CONFIG_KEYS = (
    "benchmark_version",
    "prompt_strategy",
    "test_set",
    "tools",
    "reasoning",
    "reasoning_budget",
    "precision",
    "context_tokens",
    "output_tokens",
    "hardware",
    "concurrency",
    "cost_basis",
)


class Attribution(Shape):
    source_name: str
    licence: str
    licence_url: str
    source_url: str


class BenchmarkResult(Shape):
    id: str
    benchmark_id: str
    model_id: str
    model_name: str
    score: float
    unit: str
    reported_by: Literal["company", "independent"]
    source_url: str
    source_name: str
    retrieved_at: str
    evaluated_at: str | None
    config: dict[str, str | int | float | None]
    contamination_warning: str | None
    notes: str | None
    attribution: Attribution | None = None


class BenchmarkPage(Page[Benchmark]):
    attributions: list[Attribution]


class ResultPage(Page[BenchmarkResult]):
    attributions: list[Attribution]


class ResultCreate(Shape):
    benchmark_id: str
    model_id: str
    score: float = Field(allow_inf_nan=False)
    unit: str | None = Field(default=None, max_length=40)
    reported_by: Literal["company", "independent"]
    source_url: str = Field(min_length=8, max_length=2000)
    source_name: str = Field(min_length=1, max_length=200)
    evaluated_at: str | None = None
    config: dict[str, str | int | float | None] = Field(default_factory=dict)
    contamination_warning: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)


class ModelDetail(ModelSummary):
    version: Fact[str]
    release: Fact[str]
    architecture_fact: Fact[str]
    params_total_b: Fact[float]
    params_active_b: Fact[float]
    context_input: Fact[int]
    context_output: Fact[int]
    capabilities: CapabilityFlags
    speed: Speed
    pricing: Pricing
    deployment: Deployment
    availability: Availability
    improvements: Fact[str]
    limitations: Fact[str]
    previous_model: NamedRef | None
    benchmarks: list[BenchmarkResult]
    developments: list[DevelopmentSummary]
    prices: list[PricePoint]
    developer_id: str | None = None
    marks: Marks = Field(default_factory=Marks)


class ModelPatch(Shape):
    """Owner corrections. source_url is mandatory: a corrected fact still needs a source."""

    source_url: str = Field(min_length=8, max_length=2000)
    source_name: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    version: str | None = Field(default=None, max_length=80)
    release_date: str | None = Field(default=None, max_length=10)
    architecture: str | None = Field(default=None, max_length=80)
    open_weights: bool | None = None
    params_total_b: float | None = Field(default=None, gt=0)
    params_active_b: float | None = Field(default=None, gt=0)
    context_input_tokens: int | None = Field(default=None, gt=0)
    context_output_tokens: int | None = Field(default=None, gt=0)
    license: str | None = Field(default=None, max_length=120)
    weights_url: str | None = Field(default=None, max_length=2000)
    vram_gb: float | None = Field(default=None, gt=0)
    engines: list[str] | None = Field(default=None, max_length=20)
    categories: list[str] | None = Field(default=None, max_length=20)
    improvements: str | None = Field(default=None, max_length=2000)
    limitations: str | None = Field(default=None, max_length=2000)


class Reproduction(Shape):
    url: str
    note: str


class Capability(Shape):
    id: str
    title: str
    category: str
    demo_url: str | None
    model: str | None
    discovered_by: str | None
    discovered_at: str | None
    what_happened: str | None
    conditions: str | None
    reproduced: Literal["yes", "partial", "no", "unknown"]
    reproductions: list[Reproduction]
    previous_models: Literal["yes", "no", "unknown"]
    limitations: str | None
    credibility: Literal["high", "medium", "low", "unknown"]
    credibility_reason: str
    evidence: EvidenceClass
    development_id: str | None


class CapabilityFields(Shape):
    category: str | None = Field(default=None, max_length=80)
    demo_url: str | None = Field(default=None, max_length=2000)
    model: str | None = Field(default=None, max_length=200)
    discovered_by: str | None = Field(default=None, max_length=200)
    discovered_at: str | None = Field(default=None, max_length=30)
    what_happened: str | None = Field(default=None, max_length=5000)
    conditions: str | None = Field(default=None, max_length=5000)
    reproduced: Literal["yes", "partial", "no", "unknown"] | None = None
    reproductions: list[Reproduction] | None = Field(default=None, max_length=20)
    previous_models: Literal["yes", "no", "unknown"] | None = None
    limitations: str | None = Field(default=None, max_length=5000)
    evidence: EvidenceClass | None = None


class CapabilityCreate(CapabilityFields):
    title: str = Field(min_length=3, max_length=300)


class CapabilityPatch(CapabilityFields):
    title: str | None = Field(default=None, min_length=3, max_length=300)


class Trending(Shape):
    hf_upvotes: int | None = None
    hn_points: int | None = None
    discussions: int = 0


class Report(Shape):
    what_changed: str | None = None
    main_finding: str | None = None
    evidence: str | None = None
    limitations: str | None = None
    significance: str | None = None
    method: Literal["abstract_extract", "fireworks", "owner"] | None = None


class Paper(Shape):
    id: str
    arxiv_id: str | None
    title: str
    authors: list[str]
    labs: list[str]
    published_at: str | None
    url: str
    pdf_url: str | None
    code_url: str | None
    weights_url: str | None
    tags: list[str]
    trending: Trending
    report: Report
    concepts: list[ConceptRef]
    development_id: str | None


class Repo(Shape):
    id: str
    url: str
    description: str | None
    stars: int | None
    stars_delta_7d: int | None
    forks: int | None
    language: str | None
    topics: list[str]
    created_at: str | None
    pushed_at: str | None
    category: str
    maintenance: Literal["active", "slowing", "stale", "archived", "unknown"]
    latest_release: ReleaseRef | None
    related_projects: list[NamedRef]


class ReleaseRef(Shape):
    tag: str
    published_at: str | None
    url: str


class Release(Shape):
    id: str
    repo_id: str
    tag: str
    name: str | None
    published_at: str | None
    url: str
    highlights: list[str]


class TechnologyWeek(Shape):
    week: str
    papers: int
    discussions: int
    repos: int


class Technology(Shape):
    id: str
    name: str
    concept: ConceptRef | None
    first_seen_at: str | None
    orgs: list[str]
    trend: Literal["rising", "steady", "declining", "insufficient_data"]
    evidence_vs_hype: Literal["supported", "mixed", "unsupported", "unknown"]
    evidence_reason: str
    adoption: str | None
    series: list[TechnologyWeek]
    papers: list[Paper]
    repos: list[Repo]


class CompareCell(Shape):
    model_id: str
    result: BenchmarkResult | None


class CompareRow(Shape):
    benchmark: Benchmark
    cells: list[CompareCell]
    comparable: bool
    differences: list[str]


class Derived(Shape):
    label: str
    formula: str
    values: list[float | None]
    unit: str


class Comparison(Shape):
    models: list[NamedRef]
    rows: list[CompareRow]
    derived: list[Derived]
    warnings: list[str]
    attributions: list[Attribution]


class PriceChange(Shape):
    key: str
    model_name: str | None
    provider: str
    kind: str
    old_price: float
    new_price: float
    change_pct: float
    observed_at: str
    source_url: str


class SelfHostRequest(Shape):
    gpu_hourly_usd: float = Field(gt=0, le=100000, allow_inf_nan=False)
    aggregate_tps: float = Field(gt=0, le=10_000_000, allow_inf_nan=False)
    utilisation: float = Field(gt=0, le=1, allow_inf_nan=False)
    model_name: str | None = Field(default=None, max_length=200)


class CalcStep(Shape):
    label: str
    formula: str
    value: float
    unit: str


class ApiOffer(Shape):
    provider: str
    model_name: str
    blended_per_1m: float
    source_url: str


class SelfHostEstimate(Shape):
    steps: list[CalcStep]
    cost_per_1m_usd: float
    api_comparison: list[ApiOffer]
    caveats: list[str]


class Company(Shape):
    id: str
    name: str
    kind: Literal["lab", "company", "researcher"]
    url: str | None
    github_org: str | None
    hf_org: str | None
    watched: bool


class CompanyCreate(Shape):
    name: str = Field(min_length=2, max_length=80)
    kind: Literal["lab", "company", "researcher"] = "company"
    url: str | None = Field(default=None, max_length=300)
    github_org: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")
    hf_org: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")
    watched: bool = True


class CompanyPatch(Shape):
    watched: bool | None = None
    url: str | None = Field(default=None, max_length=300)
    github_org: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")
    hf_org: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")


class TimelineEntry(Shape):
    at: str
    kind: Literal["announcement", "model", "paper", "github", "product", "pricing", "people", "research"]
    title: str
    url: str | None
    development_id: str | None


class HomeTimelineEntry(TimelineEntry):
    company: str


class Direction(Shape):
    concept: ConceptRef
    count: int


class CompanyDetail(Shape):
    company: Company
    timeline: list[TimelineEntry]
    models: list[ModelSummary]
    papers: list[Paper]
    repos: list[Repo]
    research_directions: list[Direction]


class Notify(Shape):
    breaking: bool = True
    models: bool = True
    papers: bool = False
    pricing: bool = True
    github: bool = False
    people: bool = True


class Watchlist(Shape):
    id: str
    name: str
    companies: list[str]
    topics: list[str]
    models: list[str]
    notify: Notify


class WatchlistCreate(Shape):
    name: str = Field(min_length=1, max_length=80)
    companies: list[str] = Field(default_factory=list, max_length=100)
    topics: list[str] = Field(default_factory=list, max_length=100)
    models: list[str] = Field(default_factory=list, max_length=100)
    notify: Notify = Field(default_factory=Notify)


class WatchlistPatch(Shape):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    companies: list[str] | None = Field(default=None, max_length=100)
    topics: list[str] | None = Field(default=None, max_length=100)
    models: list[str] | None = Field(default=None, max_length=100)
    notify: Notify | None = None


# --- home and briefing ------------------------------------------------------------


class Since(Shape):
    previous_visit_at: str | None
    window_from: str  # the previous visit, or on a first visit the start of Today's window
    first_visit: bool
    count: int
    by_kind: dict[str, int]
    top: list[DevelopmentSummary]


class Today(Shape):
    top: list[DevelopmentSummary]
    watch: list[DevelopmentSummary]


class TrendingBlock(Shape):
    papers: list[Paper]
    technologies: list[Technology]


class RecentActivity(Shape):
    heatmap: list[HeatmapDay]
    items: list[Activity]


class Count(Shape):
    count: int
    of: int


class CurriculumProgress(Shape):
    explored_or_above: int
    selected: int


class ProgressSummary(Shape):
    window_days: int
    observation: str
    concepts_moved_up: int
    concepts_needing_attention: int
    demonstrated: Count
    curriculum: CurriculumProgress
    open_problems: int
    unfinished: int


class HomeWatchlist(Shape):
    watchlists: list[Watchlist]
    entries: list[HomeTimelineEntry]


class SourceCounts(Shape):
    ok: int
    stale: int
    failing: int
    not_configured: int
    disabled: int
    never_run: int = 0
    blocked: int = 0
    last_success_at: str | None
    refreshing: bool


class Home(Shape):
    now: str
    day: str
    timezone: str
    workspace: Literal["owner", "sample"]
    since: Since
    today: Today
    new_models: list[ModelSummary]
    capabilities: list[Capability]
    trending: TrendingBlock
    relevant: list[PersonalisedItem]
    recent_activity: RecentActivity
    progress: ProgressSummary
    missed: list[MissedItem]
    project_changes: list[PersonalisedItem]
    watchlist: HomeWatchlist
    freshness: list[FreshnessItem]
    alerts: list[Alert]
    sources: SourceCounts


class BriefingIntel(Shape):
    top: list[DevelopmentSummary]
    by_kind: dict[str, int]
    models: list[ModelSummary]
    price_changes: list[PriceChange]
    papers: list[Paper]


class BriefingPersonal(Shape):
    history: ActivityHistory
    progress: ProgressSummary


class Briefing(Shape):
    period: Literal["day", "week", "month"]
    from_: str = Field(alias="from")
    to: str
    intel: BriefingIntel
    personal: BriefingPersonal
    missed: list[MissedItem]


Repo.model_rebuild()
Technology.model_rebuild()
