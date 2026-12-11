-- 0009 亲情音色陪伴（Audio8-TTS-Realistic-Air 0.6B 本地零样本克隆）
-- 伦理红线：
-- 1. 仅限家属明确授权登记（consent_status = 'given'）方可用于院内安抚播报；
-- 2. 支持随时撤回（consent_status = 'withdrawn'），撤回时同步物理删除参考音频与缓存；
-- 3. 播报内容必须过 safety.tip_unsafe 门禁，严禁虚假承诺（如"明天接你回家"）或医疗指令。

CREATE TABLE IF NOT EXISTS family_voice (
  id TEXT PRIMARY KEY,
  person_id TEXT NOT NULL REFERENCES person(id),
  relation_label TEXT NOT NULL,
  speaker_name TEXT NOT NULL DEFAULT '',
  ref_audio_path TEXT NOT NULL,
  ref_text TEXT NOT NULL,
  consent_status TEXT NOT NULL CHECK (consent_status IN ('given', 'withdrawn')),
  consented_by TEXT NOT NULL,
  consented_at TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_family_voice_person_status
  ON family_voice(person_id, consent_status, updated_at DESC);
