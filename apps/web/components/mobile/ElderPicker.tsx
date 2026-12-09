"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Dialog, Popup } from "antd-mobile";
import type { Person } from "../../lib/api";
import { displayName } from "../../lib/mobile";
import { IconChevronDown } from "../Icon";
import { ElderAvatar } from "../ui";

/** 顶部胶囊 + 底部抽屉选人；64px 整行可点、勾选圈、≤3 人不显示搜索。切人先确认。 */
export default function ElderPicker({ persons, personId, onChange }: {
  persons: Person[]; personId: string; onChange: (pid: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const person = persons.find((p) => p.id === personId) ?? null;
  const list = useMemo(() => {
    const t = q.trim();
    return t ? persons.filter((p) => `${p.name}${p.preferred_name ?? ""}${p.bed_no ?? ""}`.includes(t)) : persons;
  }, [persons, q]);

  async function choose(pid: string) {
    if (pid === personId) { setOpen(false); return; }
    setOpen(false);
    const target = persons.find((p) => p.id === pid);
    try {
      await Dialog.confirm({
        content: `切换到 ${displayName(target)}？未保存的输入会留在原老人名下。`,
        confirmText: "确认切换",
        cancelText: "留在当前",
      });
      onChange(pid);
    } catch { /* 取消 */ }
  }

  return (
    <>
      <button type="button" className="m2-capsule" onClick={() => setOpen(true)} aria-label="选择照护对象">
        {person ? (
          <>
            <ElderAvatar name={displayName(person)} seed={person.id} size={26} />
            {person.bed_no && <span className="bed">{person.bed_no} 床</span>}
            <span>{displayName(person)}</span>
          </>
        ) : (
          <span>选择照护对象</span>
        )}
        <span className="arrow"><IconChevronDown size={15} /></span>
      </button>
      <Popup className="m2-popup" visible={open} onMaskClick={() => setOpen(false)} onClose={() => setOpen(false)}
             bodyStyle={{ borderTopLeftRadius: 20, borderTopRightRadius: 20, maxHeight: "72vh", paddingBottom: 16 }}>
        <div className="m2-sheet-grab" />
        <div className="m2-picker-head">选择照护对象</div>
        {persons.length > 3 && (
          <div className="m2-picker-search">
            <input className="m2-input" placeholder="搜名字或床号" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        )}
        <div className="m2-picker-list">
          {list.map((p) => (
            <button key={p.id} type="button" className="m2-picker-row" data-on={p.id === personId}
                    onClick={() => void choose(p.id)}>
              <ElderAvatar name={displayName(p)} seed={p.id} size={40} />
              <span className="l">
                <span className="t">{p.bed_no ? `${p.bed_no} · ` : ""}{displayName(p)}</span>
                <span className="s">
                  档案名 {p.name}
                  {p.dysphagia ? ` · 吞咽${p.dysphagia}` : ""}
                  {p.care_level ? ` · ${p.care_level}` : ""}
                </span>
              </span>
              <span className="ck" />
            </button>
          ))}
          {list.length === 0 && (
            <div className="m2-empty2">
              <div>没找到</div>
              <Link className="m2-secondary-btn" style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", textDecoration: "none" }} href="/admin">
                去管理台建档
              </Link>
            </div>
          )}
        </div>
      </Popup>
    </>
  );
}