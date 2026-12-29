CREATE TABLE rounds (
  id TEXT PRIMARY KEY,
  player TEXT NOT NULL,           -- a random id from the player's browser; no personal data
  mode TEXT NOT NULL,
  day TEXT NOT NULL,
  snippets TEXT NOT NULL,         -- JSON list of snippet ids, in order
  position INTEGER NOT NULL DEFAULT 0,  -- how many are answered
  served_at INTEGER,              -- when the current question was first shown (ms); NULL between questions
  score INTEGER NOT NULL DEFAULT 0,
  finished_at INTEGER,
  name TEXT
);
CREATE UNIQUE INDEX one_daily_per_player ON rounds (player, day) WHERE mode = 'daily';
CREATE INDEX leaderboard ON rounds (mode, day, score DESC) WHERE name IS NOT NULL;

CREATE TABLE answers (
  round_id TEXT NOT NULL REFERENCES rounds (id),
  position INTEGER NOT NULL,
  player TEXT NOT NULL,
  snippet TEXT NOT NULL,
  line INTEGER NOT NULL,
  bug_type TEXT NOT NULL,
  line_ok INTEGER NOT NULL,
  type_ok INTEGER NOT NULL,
  points INTEGER NOT NULL,
  ms INTEGER NOT NULL,
  first INTEGER NOT NULL,         -- 1 if this player had never answered this snippet; only these count in the stats
  PRIMARY KEY (round_id, position)
);
CREATE INDEX answers_seen ON answers (player, snippet);
CREATE INDEX answers_first ON answers (snippet) WHERE first = 1;
