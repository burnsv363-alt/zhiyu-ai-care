-- S9 按人授权扩展：consent 分类型（text=云端文本/voice=老人录音/case=案例出院），
-- 旧行默认 text，语义不变；监护人代签路径字段；voice 授权绑定伦理审查记录。
ALTER TABLE consent ADD COLUMN kind TEXT NOT NULL DEFAULT 'text';
ALTER TABLE consent ADD COLUMN proxy_signed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE consent ADD COLUMN guardian_name TEXT;
ALTER TABLE consent ADD COLUMN guardian_relation TEXT;
ALTER TABLE consent ADD COLUMN guardian_signed_at TEXT;
ALTER TABLE consent ADD COLUMN ethics_review_id TEXT REFERENCES ethics_review(id);
CREATE INDEX IF NOT EXISTS idx_consent_person_kind ON consent(person_id, kind, recorded_at);
