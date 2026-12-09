// 智语 v2 · 共享契约（唯一来源）
// S0 骨架：只放已确认的角色与版本常量；枚举/红线常量随切片迁入。
// 纪律：所有端只能 import 这里；加字段先改这里再改端。

import { z } from "zod";

export const SCHEMA_VERSION = "02";

export const ROLE = z.enum(["caregiver", "admin"]);
export type Role = z.infer<typeof ROLE>;