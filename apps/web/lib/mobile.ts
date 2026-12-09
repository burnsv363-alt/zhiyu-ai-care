/** 移动端共享工具：当前照护对象在同一会话内跨 Tab 记忆（localStorage，仅存 id）。 */
import type { Person } from "./api";

const KEY = "zhiyu.mobile.person";

export function savedPersonId(): string {
  try { return localStorage.getItem(KEY) ?? ""; } catch { return ""; }
}

export function savePersonId(id: string) {
  try { localStorage.setItem(KEY, id); } catch { /* 隐私模式忽略 */ }
}

export function pickDefaultPerson(persons: Person[]): string {
  const saved = savedPersonId();
  if (saved && persons.some((p) => p.id === saved)) return saved;
  return persons[0]?.id ?? "";
}

export function displayName(p: Person | null | undefined): string {
  return p ? p.preferred_name || p.name : "未选择老人";
}

/** 工作台常用快捷标签：一句观察，点一下就找做法。 */
export const QUICK_TAGS = ["拒食", "翻身", "想起身", "说冷", "不肯吃药", "想回家"] as const;