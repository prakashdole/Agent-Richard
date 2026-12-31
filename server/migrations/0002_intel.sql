-- AI Intelligence tables (CONTRACT §6.1).
CREATE TABLE sources(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  category TEXT NOT NULL,
  platform TEXT NOT NULL,
  url TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  requires_key INTEGER NOT NULL DEFAULT 0,
  muted INTEGER NOT NULL DEFAULT 0,
  interval_minutes INTEGER NOT NULL DEFAULT 180,
  company_id TEXT,
  adapter TEXT NOT NULL,
  config_json TEXT NOT NULL DEFAULT '{}',
  builtin INTEGER NOT NULL DEFAULT 1,
  etag TEXT,
  failures INTEGER NOT NULL DEFAULT 0,
  last_attempt_at TEXT,
  last_success_at TEXT,
  next_attempt_at TEXT,
  last_error_code TEXT,
  last_error_message TEXT,
  item_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE items(
  id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL,
  native_id TEXT NOT NULL,
  url TEXT NOT NULL,
  canonical_url TEXT NOT NULL,
  title TEXT NOT NULL,
  author TEXT,
  summary TEXT,
  content_hash TEXT NOT NULL,
  published_at TEXT,
  fetched_at TEXT NOT NULL,
  updated_at TEXT,
  platform TEXT NOT NULL,
  item_type TEXT NOT NULL,
  arxiv_id TEXT,
  engagement_json TEXT NOT NULL DEFAULT '{}',
  raw_json TEXT NOT NULL DEFAULT '{}',
  UNIQUE(source_id, native_id)
);
CREATE INDEX items_canonical ON items(canonical_url);
CREATE INDEX items_source_fetched ON items(source_id, fetched_at);
CREATE INDEX items_arxiv ON items(arxiv_id) WHERE arxiv_id IS NOT NULL;

CREATE TABLE developments(
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  subkinds_json TEXT NOT NULL DEFAULT '[]',
  title TEXT NOT NULL,
  summary TEXT,
  primary_url TEXT NOT NULL,
  primary_item_id TEXT,
  published_at TEXT,
  first_seen_at TEXT NOT NULL,
  last_updated_at TEXT NOT NULL,
  event_at TEXT NOT NULL,
  evidence TEXT NOT NULL DEFAULT 'unverified',
  credibility_reason TEXT NOT NULL DEFAULT '',
  factors_json TEXT NOT NULL DEFAULT '{}',
  global_score INTEGER NOT NULL DEFAULT 0,
  personal_score INTEGER NOT NULL DEFAULT 0,
  concepts_json TEXT NOT NULL DEFAULT '[]',
  companies_json TEXT NOT NULL DEFAULT '[]',
  models_json TEXT NOT NULL DEFAULT '[]',
  entities_json TEXT NOT NULL DEFAULT '{}',
  sentiment TEXT NOT NULL DEFAULT 'unknown',
  status TEXT NOT NULL DEFAULT 'active',
  merged_into TEXT,
  version INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX developments_recent ON developments(status, event_at);
CREATE INDEX developments_kind ON developments(status, kind, event_at);
CREATE INDEX developments_global ON developments(status, global_score);
CREATE INDEX developments_personal ON developments(status, personal_score);

CREATE TABLE development_items(
  development_id TEXT NOT NULL,
  item_id TEXT NOT NULL UNIQUE,
  role TEXT NOT NULL,
  independent INTEGER NOT NULL DEFAULT 0,
  basis TEXT NOT NULL DEFAULT 'origin',
  suggested INTEGER NOT NULL DEFAULT 0,
  added_at TEXT NOT NULL,
  PRIMARY KEY(development_id, item_id)
);

CREATE TABLE development_keys(key TEXT PRIMARY KEY, development_id TEXT NOT NULL);
CREATE INDEX development_keys_dev ON development_keys(development_id);

CREATE TABLE development_versions(
  id TEXT PRIMARY KEY,
  development_id TEXT NOT NULL,
  at TEXT NOT NULL,
  change TEXT NOT NULL,
  snapshot_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX development_versions_dev ON development_versions(development_id, at);

CREATE TABLE claims(
  id TEXT PRIMARY KEY,
  development_id TEXT NOT NULL,
  assertion TEXT NOT NULL,
  conditions_json TEXT NOT NULL DEFAULT '[]',
  scope TEXT,
  evidence TEXT NOT NULL,
  source_item_id TEXT,
  counterevidence TEXT,
  unknowns_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL
);
CREATE INDEX claims_dev ON claims(development_id);

CREATE TABLE companies(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'company',
  url TEXT,
  github_org TEXT,
  hf_org TEXT,
  feeds_json TEXT NOT NULL DEFAULT '[]',
  aliases_json TEXT NOT NULL DEFAULT '[]',
  watched INTEGER NOT NULL DEFAULT 0,
  builtin INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE watchlists(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  companies_json TEXT NOT NULL DEFAULT '[]',
  topics_json TEXT NOT NULL DEFAULT '[]',
  models_json TEXT NOT NULL DEFAULT '[]',
  notify_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE models(
  id TEXT PRIMARY KEY,
  key TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  developer_id TEXT,
  release_date TEXT,
  version TEXT,
  open_weights INTEGER,
  categories_json TEXT NOT NULL DEFAULT '[]',
  architecture TEXT,
  params_total_b REAL,
  params_active_b REAL,
  context_input_tokens INTEGER,
  context_output_tokens INTEGER,
  capabilities_json TEXT NOT NULL DEFAULT '{}',
  speed_json TEXT NOT NULL DEFAULT '{}',
  pricing_json TEXT NOT NULL DEFAULT '{}',
  deployment_json TEXT NOT NULL DEFAULT '{}',
  availability_json TEXT NOT NULL DEFAULT '{}',
  improvements TEXT,
  limitations TEXT,
  previous_model_id TEXT,
  facts_json TEXT NOT NULL DEFAULT '{}',
  aliases_json TEXT NOT NULL DEFAULT '[]',
  development_id TEXT,
  first_seen_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX models_developer ON models(developer_id);
CREATE INDEX models_release ON models(release_date, first_seen_at);

CREATE TABLE capabilities(
  id TEXT PRIMARY KEY,
  development_id TEXT,
  title TEXT NOT NULL,
  category TEXT NOT NULL,
  demo_url TEXT,
  model TEXT,
  discovered_by TEXT,
  discovered_at TEXT,
  what_happened TEXT,
  conditions TEXT,
  reproduced TEXT NOT NULL DEFAULT 'unknown',
  reproductions_json TEXT NOT NULL DEFAULT '[]',
  previous_models TEXT NOT NULL DEFAULT 'unknown',
  limitations TEXT,
  credibility TEXT NOT NULL DEFAULT 'unknown',
  credibility_reason TEXT NOT NULL DEFAULT '',
  evidence TEXT NOT NULL DEFAULT 'unverified',
  owner_edited INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX capabilities_dev ON capabilities(development_id);

CREATE TABLE papers(
  id TEXT PRIMARY KEY,
  arxiv_id TEXT UNIQUE,
  title TEXT NOT NULL,
  authors_json TEXT NOT NULL DEFAULT '[]',
  labs_json TEXT NOT NULL DEFAULT '[]',
  abstract TEXT,
  published_at TEXT,
  url TEXT NOT NULL,
  pdf_url TEXT,
  code_url TEXT,
  weights_url TEXT,
  tags_json TEXT NOT NULL DEFAULT '[]',
  concepts_json TEXT NOT NULL DEFAULT '[]',
  trending_json TEXT NOT NULL DEFAULT '{}',
  report_json TEXT NOT NULL DEFAULT '{}',
  development_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX papers_dev ON papers(development_id);
CREATE INDEX papers_published ON papers(published_at);

CREATE TABLE technologies(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  concept_slug TEXT,
  aliases_json TEXT NOT NULL DEFAULT '[]',
  first_seen_at TEXT,
  orgs_json TEXT NOT NULL DEFAULT '[]',
  trend TEXT NOT NULL DEFAULT 'insufficient_data',
  evidence_vs_hype TEXT NOT NULL DEFAULT 'unknown',
  evidence_reason TEXT NOT NULL DEFAULT '',
  adoption TEXT,
  updated_at TEXT NOT NULL
);
CREATE TABLE technology_signals(
  technology_id TEXT NOT NULL,
  week TEXT NOT NULL,
  papers INTEGER NOT NULL DEFAULT 0,
  discussions INTEGER NOT NULL DEFAULT 0,
  repos INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(technology_id, week)
);

CREATE TABLE benchmarks(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  unit TEXT NOT NULL,
  higher_is_better INTEGER NOT NULL DEFAULT 1,
  url TEXT,
  contamination_note TEXT
);
CREATE TABLE benchmark_results(
  id TEXT PRIMARY KEY,
  benchmark_id TEXT NOT NULL REFERENCES benchmarks(id),
  model_id TEXT NOT NULL,
  score REAL NOT NULL,
  unit TEXT NOT NULL,
  reported_by TEXT NOT NULL,
  source_url TEXT NOT NULL,
  source_name TEXT NOT NULL,
  retrieved_at TEXT NOT NULL,
  evaluated_at TEXT,
  config_json TEXT NOT NULL DEFAULT '{}',
  contamination_warning TEXT,
  notes TEXT,
  created_at TEXT NOT NULL,
  dedupe_key TEXT UNIQUE
);
CREATE INDEX benchmark_results_model ON benchmark_results(model_id, benchmark_id);
CREATE INDEX benchmark_results_bench ON benchmark_results(benchmark_id);

CREATE TABLE repos(
  id TEXT PRIMARY KEY,
  url TEXT NOT NULL,
  description TEXT,
  stars INTEGER,
  forks INTEGER,
  language TEXT,
  topics_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT,
  pushed_at TEXT,
  archived INTEGER NOT NULL DEFAULT 0,
  category TEXT NOT NULL DEFAULT 'other',
  latest_release_json TEXT,
  maintenance TEXT NOT NULL DEFAULT 'unknown',
  first_seen_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE repo_snapshots(
  repo_id TEXT NOT NULL,
  day TEXT NOT NULL,
  stars INTEGER NOT NULL,
  PRIMARY KEY(repo_id, day)
);
CREATE TABLE releases(
  id TEXT PRIMARY KEY,
  repo_id TEXT NOT NULL,
  tag TEXT NOT NULL,
  name TEXT,
  published_at TEXT,
  url TEXT NOT NULL,
  highlights_json TEXT NOT NULL DEFAULT '[]',
  UNIQUE(repo_id, tag)
);
CREATE INDEX releases_published ON releases(published_at);

CREATE TABLE prices(
  id TEXT PRIMARY KEY,
  model_id TEXT,
  model_name TEXT,
  provider TEXT NOT NULL,
  kind TEXT NOT NULL,
  price REAL NOT NULL,
  currency TEXT NOT NULL DEFAULT 'USD',
  unit TEXT NOT NULL,
  gpu TEXT,
  observed_at TEXT NOT NULL,
  source_url TEXT NOT NULL,
  source_name TEXT NOT NULL
);
CREATE INDEX prices_series ON prices(model_name, provider, kind, gpu, observed_at);
CREATE INDEX prices_model ON prices(model_id);
