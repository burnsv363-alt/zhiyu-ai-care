"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { api, errText, isUnauthorized, type Person } from "./api";
import { pickDefaultPerson, savePersonId } from "./mobile";

// ─── Context shape ───────────────────────────────────────────────────────────

export interface PersonContextValue {
  persons: Person[];
  personId: string;
  /** 切换老人；同时写 localStorage */
  selectPerson: (id: string) => void;
  ready: boolean;
  err: string;
}

const PersonContext = createContext<PersonContextValue | null>(null);

// ─── Provider ────────────────────────────────────────────────────────────────

/**
 * 在 MobileShell 层挂载；单次加载 persons 列表，所有移动端页面共享同一份数据。
 * 切换老人时写 localStorage，刷新后仍能恢复上次选中项。
 */
export function PersonProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [persons, setPersons] = useState<Person[]>([]);
  const [personId, setPersonIdRaw] = useState("");
  const [ready, setReady] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    let alive = true;
    api
      .persons()
      .then((r) => {
        if (!alive) return;
        setPersons(r.persons);
        setPersonIdRaw(pickDefaultPerson(r.persons));
        setReady(true);
      })
      .catch((e) => {
        if (!alive) return;
        if (isUnauthorized(e)) {
          router.replace("/login");
          return;
        }
        setErr(errText(e));
        setReady(true);
      });
    return () => { alive = false; };
  }, [router]);

  function selectPerson(id: string) {
    setPersonIdRaw(id);
    savePersonId(id);
  }

  return (
    <PersonContext.Provider value={{ persons, personId, selectPerson, ready, err }}>
      {children}
    </PersonContext.Provider>
  );
}

// ─── Consumer hook ───────────────────────────────────────────────────────────

/**
 * 读取 PersonContext。必须在 PersonProvider 内部使用（即移动端页面）。
 * 若在 Provider 外调用（如桌面端组件），抛出明确错误而非静默失败。
 */
export function usePersonContext(): PersonContextValue {
  const ctx = useContext(PersonContext);
  if (!ctx) {
    throw new Error("usePersonContext must be used inside <PersonProvider>. Check that MobileShell wraps this component.");
  }
  return ctx;
}
