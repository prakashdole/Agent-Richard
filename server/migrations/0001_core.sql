-- Platform tables (CONTRACT §6.1).
CREATE TABLE settings(key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
CREATE TABLE app_state(key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE jobs(
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  dedupe_key TEXT,
  state TEXT NOT NULL DEFAULT 'queued',
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3,
  lease_until TEXT,
  run_after TEXT,
  payload_json TEXT,
  result_json TEXT,
  error_code TEXT,
  error_message TEXT,
  progress TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX jobs_active_dedupe ON jobs(dedupe_key)
  WHERE dedupe_key IS NOT NULL AND state IN ('queued','running','retryable');
CREATE INDEX jobs_due ON jobs(state, run_after);
CREATE INDEX jobs_created ON jobs(created_at);

CREATE TABLE idempotency(
  key TEXT PRIMARY KEY,
  route TEXT NOT NULL,
  status INTEGER NOT NULL,
  response_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE usage_ledger(
  id TEXT PRIMARY KEY,
  provider TEXT NOT NULL,
  model TEXT,
  task TEXT,
  input_tokens INTEGER,
  output_tokens INTEGER,
  reserved_usd REAL NOT NULL DEFAULT 0,
  actual_usd REAL,
  unknown_cost INTEGER NOT NULL DEFAULT 0,
  request_id TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX usage_created ON usage_ledger(created_at);

CREATE TABLE marks(
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  saved INTEGER NOT NULL DEFAULT 0,
  seen_at TEXT,
  explored_at TEXT,
  hidden INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(entity_type, entity_id)
);

CREATE TABLE notes(
  id TEXT PRIMARY KEY,
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  body TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX notes_entity ON notes(entity_type, entity_id);

CREATE TABLE alerts(
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  body TEXT,
  entity_type TEXT,
  entity_id TEXT,
  created_at TEXT NOT NULL,
  seen_at TEXT,
  dedupe_key TEXT UNIQUE
);
CREATE INDEX alerts_created ON alerts(created_at);

CREATE VIRTUAL TABLE search_index USING fts5(
  entity_type UNINDEXED, entity_id UNINDEXED, title, body, tags, day UNINDEXED, route UNINDEXED,
  tokenize = "unicode61 remove_diacritics 2"
);
CREATE TABLE search_map(
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  rowid_ref INTEGER NOT NULL,
  PRIMARY KEY(entity_type, entity_id)
);
