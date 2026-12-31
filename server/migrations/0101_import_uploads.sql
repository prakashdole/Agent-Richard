-- Full export uploads. The file itself lives in RICHARD_DATA_DIR/imports/; these rows hold no
-- message text. The import_ prefix keeps them out of backups.
CREATE TABLE import_uploads (
  id TEXT PRIMARY KEY,
  file_name TEXT NOT NULL,
  origin TEXT NOT NULL,
  warnings_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

CREATE TABLE import_upload_items (
  upload_id TEXT NOT NULL REFERENCES import_uploads(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  origin TEXT NOT NULL,
  title TEXT NOT NULL,
  external_id TEXT,
  started_at TEXT,
  updated_at TEXT,
  model TEXT,
  turn_count INTEGER NOT NULL,
  fingerprint TEXT NOT NULL,
  status TEXT NOT NULL,                    -- new | duplicate | revision, when indexed
  existing_id TEXT,
  state TEXT NOT NULL DEFAULT 'pending',   -- pending | imported | skipped
  member TEXT,                             -- zip member; NULL for a bare file
  kind TEXT NOT NULL,                      -- json | activity | html
  spans_json TEXT NOT NULL,                -- [[byte offset, byte length], …] in the member
  PRIMARY KEY (upload_id, key)
);

-- A preview built from an upload is dropped when that upload is cancelled.
ALTER TABLE import_previews ADD COLUMN upload_id TEXT;
