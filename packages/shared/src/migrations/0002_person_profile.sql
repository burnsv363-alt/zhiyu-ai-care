-- S8a 档案扩充：照护相关背景字段（全部可空；只作人读背景，不进模型 payload）
ALTER TABLE person ADD COLUMN gender TEXT;
ALTER TABLE person ADD COLUMN birth_year INTEGER;
ALTER TABLE person ADD COLUMN care_level TEXT;
ALTER TABLE person ADD COLUMN mobility TEXT;
ALTER TABLE person ADD COLUMN diet_texture TEXT;
ALTER TABLE person ADD COLUMN allergies TEXT;
ALTER TABLE person ADD COLUMN communication TEXT;
ALTER TABLE person ADD COLUMN emergency_name TEXT;
ALTER TABLE person ADD COLUMN emergency_phone TEXT;
ALTER TABLE person ADD COLUMN admitted_on TEXT;
