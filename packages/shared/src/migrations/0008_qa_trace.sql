-- 问答调用链（可观测）：每问一条，落检索/生成/兜底的关键数值。
-- 只增不改旧迁移；不存答案正文（正文在 kb_query_audit 已有留痕），这里存"这次是怎么答出来的"。
CREATE TABLE IF NOT EXISTS qa_trace (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  actor TEXT NOT NULL,
  role TEXT,
  person_id TEXT,
  question TEXT NOT NULL,
  q_len INTEGER,
  domain TEXT,
  mode TEXT,
  answered INTEGER NOT NULL DEFAULT 0,
  refused_reason TEXT,
  hits_n INTEGER NOT NULL DEFAULT 0,
  top_score REAL,
  hit_ids TEXT,
  model_used INTEGER NOT NULL DEFAULT 0,
  net_used INTEGER NOT NULL DEFAULT 0,
  ref_used INTEGER NOT NULL DEFAULT 0,
  history_n INTEGER NOT NULL DEFAULT 0,
  latency_ms INTEGER,
  fallback TEXT
);

CREATE INDEX IF NOT EXISTS idx_qa_trace_created ON qa_trace(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_qa_trace_mode ON qa_trace(mode);
