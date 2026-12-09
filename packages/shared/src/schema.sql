-- 智语 v2 · 表结构（唯一 DDL 来源）
-- 迁移只增不改；本文件每次启动幂等重放（CREATE IF NOT EXISTS）。
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- S1：账号与会话
CREATE TABLE IF NOT EXISTS account (
  id TEXT PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('caregiver','admin')),
  display_name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  failed_attempts INTEGER NOT NULL DEFAULT 0,
  locked_until TEXT,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session (
  id TEXT PRIMARY KEY,
  account_id TEXT NOT NULL REFERENCES account(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_session_account ON session(account_id);

-- S1：老人档案（最小身份；授权状态在 S4 的 consent 表）
CREATE TABLE IF NOT EXISTS person (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  preferred_name TEXT,
  bed_no TEXT,
  note TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- S1：审计（所有写操作；actor 必填）
CREATE TABLE IF NOT EXISTS audit (
  id TEXT PRIMARY KEY,
  actor TEXT NOT NULL,
  role TEXT NOT NULL,
  action TEXT NOT NULL,
  target TEXT NOT NULL,
  before TEXT,
  after TEXT,
  ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_target ON audit(target, ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit(actor, ts DESC);

-- S2：经验治理（提示 = 关于某位老人的有条件做法；人审才升格）
CREATE TABLE IF NOT EXISTS tip (
  id TEXT PRIMARY KEY,
  person_id TEXT NOT NULL REFERENCES person(id),
  content TEXT NOT NULL,
  source TEXT NOT NULL,
  source_feedback_id TEXT,
  conditions TEXT NOT NULL DEFAULT '',
  exclusions TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','confirmed','paused','retired')),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tip_person ON tip(person_id, status);

CREATE TABLE IF NOT EXISTS tip_version (
  id TEXT PRIMARY KEY,
  tip_id TEXT NOT NULL REFERENCES tip(id),
  status TEXT NOT NULL,
  conditions TEXT NOT NULL,
  exclusions TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  actor TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tip_version ON tip_version(tip_id, created_at);

-- S2：沟通辅助会话与当次反馈（反馈永不自动升格为提示）
CREATE TABLE IF NOT EXISTS assist_session (
  id TEXT PRIMARY KEY,
  person_id TEXT NOT NULL REFERENCES person(id),
  account_id TEXT NOT NULL REFERENCES account(id),
  observation TEXT NOT NULL,
  guess TEXT NOT NULL DEFAULT '',
  context TEXT NOT NULL DEFAULT '',
  selected_tip_ids TEXT NOT NULL DEFAULT '[]',
  state TEXT NOT NULL CHECK (state IN ('probing','suggested','safety_hold')),
  response_json TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback (
  id TEXT PRIMARY KEY,
  session_id TEXT REFERENCES assist_session(id),
  person_id TEXT NOT NULL REFERENCES person(id),
  attempted_action TEXT NOT NULL,
  observed_text TEXT NOT NULL,
  label TEXT NOT NULL CHECK (label IN ('有帮助','无明显变化','更不安','无法判断')),
  confirmed_by TEXT NOT NULL,
  confirmed_at TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_feedback_person ON feedback(person_id, confirmed_at);

-- S4：按人授权硬闸 + 告知版本 + 模型调用审计 + 全局开关
CREATE TABLE IF NOT EXISTS notice_version (
  id TEXT PRIMARY KEY,
  version TEXT NOT NULL UNIQUE,
  text TEXT NOT NULL,
  recipient TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consent (
  id TEXT PRIMARY KEY,
  person_id TEXT NOT NULL REFERENCES person(id),
  status TEXT NOT NULL CHECK (status IN ('given','withdrawn')),
  notice_version_id TEXT REFERENCES notice_version(id),
  note TEXT,
  recorded_by TEXT NOT NULL,
  recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_consent_person ON consent(person_id, recorded_at);

-- S9：伦理/专业审查记录（机构级闸；无 approved 记录=老人录音一律拒录）。
-- simulated=1 仅供演示/测试虚构记录，正式库不得登记虚构审查。
CREATE TABLE IF NOT EXISTS ethics_review (
  id TEXT PRIMARY KEY,
  scope TEXT NOT NULL,
  organization TEXT NOT NULL,
  conclusion TEXT NOT NULL CHECK (conclusion IN ('approved','rejected','pending')),
  doc_no TEXT,
  reviewed_at TEXT,
  simulated INTEGER NOT NULL DEFAULT 0,
  note TEXT,
  recorded_by TEXT NOT NULL,
  recorded_at TEXT NOT NULL
);

-- S11：护理知识库（文档级人审闸；未 confirmed 的文档其条目一律不检索）
CREATE TABLE IF NOT EXISTS kb_document (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  filename TEXT NOT NULL,
  format TEXT NOT NULL CHECK (format IN ('md','txt','pdf','docx')),
  source_type TEXT NOT NULL DEFAULT 'upload' CHECK (source_type IN ('upload','seed')),
  license_note TEXT NOT NULL DEFAULT '',
  simulated INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','confirmed','retired')),
  chunk_n INTEGER NOT NULL DEFAULT 0,
  uploaded_by TEXT NOT NULL,
  uploaded_at TEXT NOT NULL,
  reviewed_by TEXT,
  reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS kb_entry (
  id TEXT PRIMARY KEY,
  doc_id TEXT NOT NULL REFERENCES kb_document(id),
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  domain TEXT NOT NULL DEFAULT 'general',
  embedding BLOB NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_kb_entry_doc ON kb_entry(doc_id);

-- S11：问答留痕（出处/模式/命中/联网 URL；拒答也留痕）
CREATE TABLE IF NOT EXISTS kb_query_audit (
  id TEXT PRIMARY KEY,
  actor TEXT NOT NULL,
  question TEXT NOT NULL,
  domain TEXT NOT NULL,
  mode TEXT NOT NULL,
  hit_ids TEXT NOT NULL DEFAULT '[]',
  net_urls TEXT NOT NULL DEFAULT '[]',
  answered INTEGER NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_call_audit (
  id TEXT PRIMARY KEY,
  session_id TEXT,
  person_id TEXT NOT NULL,
  consent_id TEXT,
  origin TEXT,
  model TEXT,
  status TEXT NOT NULL,
  latency_ms INTEGER,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_model_call_person ON model_call_audit(person_id, created_at);

CREATE TABLE IF NOT EXISTS model_switch (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  enabled INTEGER NOT NULL DEFAULT 0,
  updated_by TEXT NOT NULL DEFAULT 'system',
  updated_at TEXT NOT NULL DEFAULT ''
);
INSERT OR IGNORE INTO model_switch (id, enabled, updated_by, updated_at) VALUES (1, 0, 'system', '');

-- S3：事件记录与交接（草稿不落库；确认是人的动作；纠错作废旧条不删）
CREATE TABLE IF NOT EXISTS utterance (
  id TEXT PRIMARY KEY,
  person_id TEXT NOT NULL REFERENCES person(id),
  ts TEXT NOT NULL,
  asr_text TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'text',
  account_id TEXT REFERENCES account(id),
  deleted INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS event (
  id TEXT PRIMARY KEY,
  person_id TEXT NOT NULL REFERENCES person(id),
  ts TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT '其他',
  action TEXT NOT NULL,
  disposition TEXT,
  followup TEXT,
  utterance_id TEXT REFERENCES utterance(id),
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','confirmed','void')),
  corrects_id TEXT,
  confirmed_by TEXT,
  confirmed_at TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_event_person_ts ON event(person_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_event_status ON event(person_id, status);

CREATE TABLE IF NOT EXISTS followup_log (
  id TEXT PRIMARY KEY,
  event_id TEXT NOT NULL UNIQUE REFERENCES event(id),
  ts TEXT NOT NULL,
  closed_by TEXT NOT NULL,
  note TEXT
);

CREATE TABLE IF NOT EXISTS handover_claim (
  id TEXT PRIMARY KEY,
  event_id TEXT NOT NULL UNIQUE REFERENCES event(id),
  claimed_by TEXT NOT NULL,
  claimed_at TEXT NOT NULL
);

-- S8：意图类别目录（服务端固定；冷启动只输出类别+候选，不硬猜）
CREATE TABLE IF NOT EXISTS intent_category (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  sort_order INTEGER NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO intent_category (id, label, description, sort_order) VALUES
  ('discomfort', '身体不适', '疼、闷、呛、冷、热等身体感受的表达', 1),
  ('need', '有需求', '想吃、想喝、想拿东西、想上厕所等具体需求', 2),
  ('social', '社交表达', '想家、想见人、聊天、问候等社交意愿', 3),
  ('emotion', '情绪表达', '高兴、烦躁、害怕、委屈等情绪流露', 4),
  ('refusal', '拒绝', '不想吃、不想动、不要陪等当下拒绝', 5),
  ('other', '其他', '以上都不像；先记录，不硬猜', 6);

-- S8：老人案例库（每老人独立；表达→意图→动作→结果；人确认才生效，只检索 confirmed）
CREATE TABLE IF NOT EXISTS elder_case (
  id TEXT PRIMARY KEY,
  person_id TEXT NOT NULL REFERENCES person(id),
  expression TEXT NOT NULL,
  expression_norm TEXT NOT NULL DEFAULT '',
  intent_category TEXT NOT NULL REFERENCES intent_category(id),
  intent_detail TEXT NOT NULL DEFAULT '',
  action TEXT NOT NULL DEFAULT '',
  outcome TEXT NOT NULL DEFAULT '',
  weight_real REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','confirmed','retired')),
  source_interaction_id TEXT,
  confirmed_by TEXT,
  confirmed_at TEXT,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_elder_case_person ON elder_case(person_id, status);

-- S8：意图推断会话（老人话语→意图候选→动作候选；结构化记录快照；幂等）
CREATE TABLE IF NOT EXISTS intent_session (
  id TEXT PRIMARY KEY,
  person_id TEXT NOT NULL REFERENCES person(id),
  account_id TEXT NOT NULL REFERENCES account(id),
  transcript TEXT NOT NULL,
  confidence REAL,
  low_confidence INTEGER NOT NULL DEFAULT 0,
  context TEXT NOT NULL DEFAULT '',
  category_id TEXT REFERENCES intent_category(id),
  intent_detail TEXT NOT NULL DEFAULT '',
  selected_tip_ids TEXT NOT NULL DEFAULT '[]',
  selected_case_ids TEXT NOT NULL DEFAULT '[]',
  state TEXT NOT NULL CHECK (state IN ('cold_start','ranked','low_confidence','suggested','safety_hold')),
  response_json TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);

-- S8：两类结构化反馈（意图纠正/动作评价；人核才存；权重只由已确认反馈调整）
CREATE TABLE IF NOT EXISTS case_feedback (
  id TEXT PRIMARY KEY,
  session_id TEXT REFERENCES intent_session(id),
  person_id TEXT NOT NULL REFERENCES person(id),
  kind TEXT NOT NULL CHECK (kind IN ('intent_correction','action_eval')),
  guessed_category TEXT,
  actual_category TEXT,
  action TEXT NOT NULL DEFAULT '',
  satisfied INTEGER,
  observed_text TEXT NOT NULL DEFAULT '',
  case_id TEXT REFERENCES elder_case(id),
  draft_case_id TEXT REFERENCES elder_case(id),
  event_id TEXT REFERENCES event(id),
  confirmed_by TEXT NOT NULL,
  confirmed_at TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_case_feedback_person ON case_feedback(person_id, confirmed_at);