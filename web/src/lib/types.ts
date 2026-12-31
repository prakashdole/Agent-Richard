// Every shape comes from the server's OpenAPI description (`npm run api:types`).
import type { components } from "./api.gen";

// The server serialises every field of a response model, including those with defaults,
// so nothing in a response is ever missing (it may still be null).
type Full<T> = T extends object ? { [K in keyof T]-?: Full<T[K]> } : T;
type S = Full<components["schemas"]>;

export type DevelopmentSummary = S["DevelopmentSummary"];
export type DevelopmentDetail = S["DevelopmentDetail"];
export type Factor = S["Factor"];
export type Note = S["Note_"];
export type Marks = S["Marks"];
export type ConceptRef = S["ConceptRef"];
export type EntityRef = S["EntityRef"];
export type Level = DevelopmentSummary["global_level"];
export type ConceptStatus = ConceptRef["status"];
export type EvidenceStrength = S["EvidenceItem"]["strength"];
export type ActivityKind = S["Activity"]["kind"];
export type Origin = S["ConversationSummary"]["origin"];
export type FindingKind = S["Finding"]["kind"];
export type Delegation = NonNullable<S["Finding"]["delegation"]>;

export type ModelSummary = S["ModelSummary"];
export type ModelDetail = S["ModelDetail"];
export type BenchmarkResult = S["BenchmarkResult"];
export type Benchmark = S["Benchmark"];
export type Attribution = S["Attribution"];
export type ResultPage = S["ResultPage"];
export type Comparison = S["Comparison"];
export type Capability = S["Capability"];
export type Paper = S["Paper"];
export type Repo = S["Repo"];
export type Release = S["Release"];
export type Technology = S["Technology"];
export type PricePoint = S["PricePoint"];
export type PriceChange = S["PriceChange"];
export type SelfHostEstimate = S["SelfHostEstimate"];
export type Company = S["Company"];
export type CompanyDetail = S["CompanyDetail"];
export type Watchlist = S["Watchlist"];
export type TimelineEntry = S["TimelineEntry"];
export type SourceStatus = S["SourceStatus"];
export type Job = S["Job"];
export type Alert = S["Alert"];
export type Usage = S["Usage"];

export type Activity = S["Activity"];
export type HeatmapDay = S["HeatmapDay"];
export type ActivityHistory = S["ActivityHistory"];
export type Turn = S["Turn"];
export type Redaction = S["Redaction"];
export type Finding = S["Finding"];
export type PreviewConversation = S["PreviewConversation"];
export type ImportPreview = S["ImportPreview"];
export type ConfirmResult = S["ConfirmResult"];
export type ExternalAnalysis = S["ExternalAnalysis"];
export type ConversationSummary = S["ConversationSummary"];
export type ConversationDetail = S["ConversationDetail"];
export type ConceptSummary = S["ConceptSummary"];
export type ConceptDetail = S["ConceptDetail"];
export type Domain = S["Domain"];
export type Gap = S["Gap"];
export type DependencyReport = S["DependencyReport"];
export type Project = S["Project"];
export type ProjectDetail = S["ProjectDetail"];
export type ProjectEvent = S["ProjectEvent"];
export type ExperimentSummary = S["ExperimentSummary"];
export type Experiment = S["Experiment"];
export type ExperimentBest = S["ExperimentBest"];
export type ExperimentComparison = S["ExperimentComparison"];
export type Resource = S["Resource"];
export type Analytics = S["Analytics"];
export type MissedItem = S["MissedItem"];
export type PersonalisedItem = S["PersonalisedItem"];
export type FreshnessItem = S["FreshnessItem"];
export type Home = S["Home"];
export type Visit = S["Visit"];
export type Briefing = S["Briefing"];
export type Settings = S["Settings"];
export type ImportIndex = S["ImportIndex"];
export type IndexedConversation = S["IndexedConversation"];
export type BatchPreview = S["BatchPreview"];
export type SearchHit = S["SearchHit"];

export type Page<T> = { items: T[]; next_cursor: string | null; total: number | null };
/** Some lists arrive as a bare array, others wrapped in { items }. */
export type Listish<T> = T[] | { items: T[] };
export const asList = <T,>(data: Listish<T> | undefined): T[] => (Array.isArray(data) ? data : (data?.items ?? []));
export type FactorName = keyof Settings["ranking_weights"] & string;
export type Fact<T> = { value: T | null; kind: string | null; source_url: string | null; source_name: string | null; retrieved_at: string | null };
export type EvidenceClass = Capability["evidence"];
