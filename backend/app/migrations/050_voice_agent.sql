-- 050_voice_agent: conversation sessions and a turn log for the voice agent.
CREATE TABLE IF NOT EXISTS agent_sessions (
  id TEXT PRIMARY KEY,
  worker_id INTEGER NOT NULL,
  language TEXT,
  state TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_sessions_worker ON agent_sessions(worker_id);
CREATE TABLE IF NOT EXISTS agent_turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  role TEXT NOT NULL,
  text TEXT,
  tool TEXT,
  at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_turns_session ON agent_turns(session_id);
