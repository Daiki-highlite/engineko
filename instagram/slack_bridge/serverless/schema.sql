CREATE TABLE IF NOT EXISTS jobs (
  key TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  payload TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'queued',
  due INTEGER NOT NULL,
  started INTEGER,
  media_id TEXT,
  creation_id TEXT,
  error TEXT
);
CREATE INDEX IF NOT EXISTS jobs_due ON jobs(state,due);
CREATE TABLE IF NOT EXISTS observations (
  media_id TEXT NOT NULL,
  window INTEGER NOT NULL,
  data TEXT NOT NULL,
  PRIMARY KEY (media_id, window)
);
CREATE TABLE IF NOT EXISTS followers (
  day TEXT PRIMARY KEY,
  observed INTEGER NOT NULL,
  count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS target (
  singleton INTEGER PRIMARY KEY CHECK(singleton=1),
  identity TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
  media_id TEXT NOT NULL,
  observed INTEGER NOT NULL,
  data TEXT NOT NULL,
  PRIMARY KEY (media_id,observed)
);

CREATE TABLE IF NOT EXISTS media_leases (
  key TEXT PRIMARY KEY, expires INTEGER NOT NULL, size INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_usage (
  day TEXT PRIMARY KEY, calls INTEGER NOT NULL CHECK(calls>=0 AND calls<=20)
);
