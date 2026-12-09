-- S8 事件链复用为结构化交互记录：只增字段，旧记录 NULL 不受影响。
ALTER TABLE utterance ADD COLUMN confidence REAL;
ALTER TABLE event ADD COLUMN intent_id TEXT;
ALTER TABLE event ADD COLUMN case_id TEXT;
ALTER TABLE event ADD COLUMN confidence REAL;
