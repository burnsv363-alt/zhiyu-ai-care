"use client";

import { usePersonContext } from "./PersonContext";
import type { Person } from "./api";

export interface UsePersonsResult {
  /** 老人列表，加载完成前为空数组 */
  persons: Person[];
  /** 当前选中的老人 ID */
  personId: string;
  /** 切换当前老人，同时写 localStorage */
  selectPerson: (id: string) => void;
  /** 数据已就绪（无论成功或失败）*/
  ready: boolean;
  /** 加载错误文本，无错误时为空字符串 */
  err: string;
}

/**
 * 读取 PersonContext，对外提供与之前相同的接口。
 * 所有移动端页面通过此 hook 访问同一份 persons 数据，
 * 不再各自发起 /api/persons 请求，消除切 Tab 时的重复加载与闪烁。
 */
export function usePersons(): UsePersonsResult {
  const { persons, personId, selectPerson, ready, err } = usePersonContext();
  return { persons, personId, selectPerson, ready, err };
}
