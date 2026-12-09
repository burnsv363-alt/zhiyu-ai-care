-- 管理端升级批：知识库分「护理 / 系统」两类 + 家属联系人可多条（表单可增删条目）。只增不改旧迁移。
ALTER TABLE kb_document ADD COLUMN scope TEXT NOT NULL DEFAULT 'nursing';
ALTER TABLE kb_document ADD COLUMN person_id TEXT;

CREATE TABLE IF NOT EXISTS person_contact (
  id TEXT PRIMARY KEY,
  person_id TEXT NOT NULL REFERENCES person(id),
  name TEXT NOT NULL,
  relation TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  is_primary INTEGER NOT NULL DEFAULT 0,
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_person_contact_person ON person_contact(person_id, created_at);
CREATE INDEX IF NOT EXISTS idx_kb_document_scope ON kb_document(scope, status);
