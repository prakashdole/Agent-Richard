-- Personal Tracking tables (CONTRACT §6.2). Extra columns are additive.

CREATE TABLE concepts (
  slug TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  domain TEXT NOT NULL,
  parent_slug TEXT,
  aliases_json TEXT NOT NULL DEFAULT '[]',
  prerequisites_json TEXT NOT NULL DEFAULT '[]',
  importance TEXT NOT NULL DEFAULT 'useful',
  in_curriculum INTEGER NOT NULL DEFAULT 0,
  description TEXT,
  custom INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX concepts_domain ON concepts(domain);

CREATE TABLE concept_state (
  slug TEXT PRIMARY KEY,
  status TEXT NOT NULL DEFAULT 'unexplored',
  status_source TEXT NOT NULL DEFAULT 'derived',
  owner_status TEXT,
  self_reported INTEGER NOT NULL DEFAULT 0,
  mentions INTEGER NOT NULL DEFAULT 0,
  questions INTEGER NOT NULL DEFAULT 0,
  confusions INTEGER NOT NULL DEFAULT 0,
  applied INTEGER NOT NULL DEFAULT 0,
  implemented INTEGER NOT NULL DEFAULT 0,
  demonstrated INTEGER NOT NULL DEFAULT 0,
  first_seen_at TEXT,
  last_seen_at TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE evidence (
  id TEXT PRIMARY KEY,
  concept_slug TEXT NOT NULL,
  strength TEXT NOT NULL,
  kind TEXT NOT NULL,
  source_type TEXT,
  source_id TEXT,
  at TEXT NOT NULL,
  note TEXT,
  finding_id TEXT
);
CREATE INDEX evidence_concept ON evidence(concept_slug, at);
CREATE INDEX evidence_source ON evidence(source_type, source_id);
CREATE INDEX evidence_finding ON evidence(finding_id);

CREATE TABLE activities (
  id TEXT PRIMARY KEY,
  day TEXT NOT NULL,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  details TEXT,
  minutes INTEGER,
  project_id TEXT,
  concepts_json TEXT NOT NULL DEFAULT '[]',
  source TEXT NOT NULL DEFAULT 'manual',
  source_ref TEXT,
  ai_assisted TEXT NOT NULL DEFAULT 'unknown',
  state TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  auto_key TEXT,
  owner_edited INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX activities_day ON activities(day);
CREATE INDEX activities_project ON activities(project_id);
CREATE INDEX activities_source ON activities(source_ref);
CREATE UNIQUE INDEX activities_auto ON activities(auto_key) WHERE auto_key IS NOT NULL;

CREATE TABLE conversations (
  id TEXT PRIMARY KEY,
  fingerprint TEXT NOT NULL UNIQUE,
  origin TEXT NOT NULL,
  model TEXT,
  title TEXT NOT NULL,
  external_id TEXT,
  started_at TEXT,
  imported_at TEXT NOT NULL,
  turn_count INTEGER NOT NULL,
  subject TEXT,
  project_id TEXT,
  revision_of TEXT
);
CREATE INDEX conversations_external ON conversations(origin, external_id);
CREATE INDEX conversations_when ON conversations(started_at, imported_at);

CREATE TABLE turns (
  id TEXT PRIMARY KEY,
  conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  idx INTEGER NOT NULL,
  role TEXT NOT NULL,
  text TEXT NOT NULL,
  created_at TEXT,
  UNIQUE(conversation_id, idx)
);

CREATE TABLE findings (
  id TEXT PRIMARY KEY,
  conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  text TEXT NOT NULL,
  concept_slug TEXT,
  turn_idxs_json TEXT NOT NULL DEFAULT '[]',
  confidence TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'proposed',
  delegation TEXT,
  basis TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX findings_conversation ON findings(conversation_id);
CREATE INDEX findings_kind ON findings(kind, status);
CREATE INDEX findings_concept ON findings(concept_slug);

CREATE TABLE import_previews (
  id TEXT PRIMARY KEY,
  payload_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

-- Holds only the ids a confirm produced, so a repeated confirm returns the same answer. No text.
CREATE TABLE import_results (
  preview_id TEXT PRIMARY KEY,
  result_json TEXT NOT NULL,
  confirmed_at TEXT NOT NULL
);

CREATE TABLE projects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',
  stage TEXT,
  description TEXT,
  technologies_json TEXT NOT NULL DEFAULT '[]',
  repos_json TEXT NOT NULL DEFAULT '[]',
  started_at TEXT,
  last_activity_at TEXT,
  ai_share_owner REAL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE project_events (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  at TEXT NOT NULL,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  details TEXT,
  ref TEXT,
  state TEXT
);
CREATE INDEX project_events_project ON project_events(project_id, at);

CREATE TABLE project_commits (
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  repo TEXT NOT NULL,
  sha TEXT NOT NULL,
  message TEXT NOT NULL,
  author TEXT,
  committed_at TEXT NOT NULL,
  url TEXT NOT NULL,
  PRIMARY KEY (project_id, sha)
);

CREATE TABLE experiments (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  project_id TEXT,
  run_at TEXT,
  status TEXT NOT NULL DEFAULT 'success',
  failure_reason TEXT,
  model_name TEXT,
  model_version TEXT,
  gpu TEXT,
  gpu_count INTEGER,
  gpu_memory_gb REAL,
  engine TEXT,
  engine_version TEXT,
  quantisation TEXT,
  context_length INTEGER,
  concurrency INTEGER,
  prefill_tps REAL,
  decode_tps REAL,
  aggregate_tps REAL,
  ttft_ms REAL,
  memory_used_gb REAL,
  spec_decoding_json TEXT,
  hourly_cost_usd REAL,
  config_text TEXT,
  results_text TEXT,
  notes TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX experiments_project ON experiments(project_id);
CREATE INDEX experiments_group ON experiments(model_name, gpu, engine);

CREATE TABLE resources (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  url TEXT,
  author TEXT,
  saved_at TEXT NOT NULL,
  read_status TEXT NOT NULL DEFAULT 'unread',
  read_at TEXT,
  annotations TEXT,
  tags_json TEXT NOT NULL DEFAULT '[]',
  auto_tags_json TEXT NOT NULL DEFAULT '[]',
  concepts_json TEXT NOT NULL DEFAULT '[]',
  progress REAL,
  development_id TEXT,
  conversation_id TEXT,
  updated_at TEXT NOT NULL,
  rejected_tags_json TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX resources_development ON resources(development_id);
CREATE INDEX resources_url ON resources(url);

CREATE TABLE resource_reads (
  id TEXT PRIMARY KEY,
  resource_id TEXT NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  at TEXT NOT NULL
);
CREATE INDEX resource_reads_resource ON resource_reads(resource_id, at);
