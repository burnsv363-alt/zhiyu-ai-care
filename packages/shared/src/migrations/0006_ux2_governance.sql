-- UX2 治理批：待跟进结构化（截止/已报医生）+ 初始密码首登强制修改。只增不改旧迁移。
ALTER TABLE event ADD COLUMN followup_due TEXT;
ALTER TABLE event ADD COLUMN followup_escalated INTEGER NOT NULL DEFAULT 0;
ALTER TABLE account ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0;
