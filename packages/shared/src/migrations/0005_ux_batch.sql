-- UX 完善批（S12 前置）：档案三字段 / 事件分类+预警 / 知识库分类+驳回 / 问答多轮留痕。
-- 只增不改旧迁移；kb_document 因 status CHECK 需含 rejected 而重建（复制旧行，零丢失）。
ALTER TABLE person ADD COLUMN history_tags TEXT NOT NULL DEFAULT '[]';
ALTER TABLE person ADD COLUMN dysphagia TEXT;
ALTER TABLE person ADD COLUMN diet_taboo TEXT;

ALTER TABLE event ADD COLUMN category TEXT NOT NULL DEFAULT '其他';
ALTER TABLE event ADD COLUMN alert INTEGER NOT NULL DEFAULT 0;
ALTER TABLE event ADD COLUMN alert_words TEXT NOT NULL DEFAULT '[]';

ALTER TABLE kb_query_audit ADD COLUMN history_n INTEGER NOT NULL DEFAULT 0;

PRAGMA foreign_keys=OFF;
CREATE TABLE kb_document_new (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  filename TEXT NOT NULL,
  format TEXT NOT NULL CHECK (format IN ('md','txt','pdf','docx')),
  source_type TEXT NOT NULL DEFAULT 'upload' CHECK (source_type IN ('upload','seed')),
  license_note TEXT NOT NULL DEFAULT '',
  simulated INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','confirmed','retired','rejected')),
  chunk_n INTEGER NOT NULL DEFAULT 0,
  uploaded_by TEXT NOT NULL,
  uploaded_at TEXT NOT NULL,
  reviewed_by TEXT,
  reviewed_at TEXT,
  category TEXT NOT NULL DEFAULT '其他',
  review_note TEXT NOT NULL DEFAULT ''
);
INSERT INTO kb_document_new (id, title, filename, format, source_type, license_note, simulated,
  status, chunk_n, uploaded_by, uploaded_at, reviewed_by, reviewed_at)
  SELECT id, title, filename, format, source_type, license_note, simulated,
  status, chunk_n, uploaded_by, uploaded_at, reviewed_by, reviewed_at FROM kb_document;
DROP TABLE kb_document;
ALTER TABLE kb_document_new RENAME TO kb_document;
PRAGMA foreign_keys=ON;
