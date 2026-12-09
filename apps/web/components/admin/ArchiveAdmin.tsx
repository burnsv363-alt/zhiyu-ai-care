"use client";

import { useMemo, useState } from "react";
import type { Account, Person } from "../../lib/api";
import { ElderAvatar, StatusBadge } from "../ui";

const PAGE_SIZES = [10, 20, 50] as const;
type Kind = "elder" | "staff";

/** 档案分成两类人：老人（照护对象）与护理员（账号）。各自可搜、可翻页，互不挤在一张表里。 */
export default function ArchiveAdmin({ persons, accounts, onEdit, onCreate, onGotoAccounts }: {
  persons: Person[];
  accounts: Account[];
  onEdit: (p: Person) => void;
  onCreate: () => void;
  onGotoAccounts: () => void;
}) {
  const [kind, setKind] = useState<Kind>("elder");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);

  const kw = q.trim().toLowerCase();
  const elders = useMemo(() => {
    if (!kw) return persons;
    return persons.filter((p) =>
      [p.name, p.preferred_name, p.bed_no, p.care_level, p.note, p.history?.join(" ")]
        .filter(Boolean).join(" ").toLowerCase().includes(kw));
  }, [persons, kw]);

  const staff = useMemo(() => {
    const list = accounts.filter((a) => a.role === "caregiver");
    if (!kw) return list;
    return list.filter((a) =>
      [a.username, a.display_name].filter(Boolean).join(" ").toLowerCase().includes(kw));
  }, [accounts, kw]);

  const rows = kind === "elder" ? elders : staff;
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const cur = Math.min(page, pages);
  const slice = kind === "elder"
    ? elders.slice((cur - 1) * size, cur * size)
    : staff.slice((cur - 1) * size, cur * size);

  function switchKind(k: Kind) { setKind(k); setPage(1); }

  return (
    <div className="card" data-zone="admin">
      <div className="card-head">
        <div className="k">档案（老人 {persons.length} 位 · 护理员 {accounts.filter((a) => a.role === "caregiver").length} 位）</div>
        <div className="row" style={{ gap: 8 }}>
          <span className="chip">共 {rows.length} 条 · 第 {cur}/{pages} 页</span>
          {kind === "elder" && (
            <button className="btn btn-main" style={{ minHeight: 36, padding: "4px 14px", fontSize: 13 }}
                    onClick={onCreate}>新建老人档案</button>
          )}
          {kind === "staff" && (
            <button className="btn btn-main" style={{ minHeight: 36, padding: "4px 14px", fontSize: 13 }}
                    onClick={onGotoAccounts}>去账号里新建护理员</button>
          )}
        </div>
      </div>

      <div className="row" style={{ flexWrap: "wrap", gap: 8, marginBottom: 12, alignItems: "center" }}>
        <div className="row" role="tablist" aria-label="档案类别" style={{ gap: 6 }}>
          <button className="btn btn-ghost btn-sm" data-on={kind === "elder"} aria-selected={kind === "elder"}
                  onClick={() => switchKind("elder")}>老人档案</button>
          <button className="btn btn-ghost btn-sm" data-on={kind === "staff"} aria-selected={kind === "staff"}
                  onClick={() => switchKind("staff")}>护理员档案</button>
        </div>
        <input className="input" style={{ maxWidth: 280 }}
               placeholder={kind === "elder" ? "搜姓名 / 称呼 / 床号 / 病史 / 备注" : "搜用户名 / 显示名"}
               value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        {q && (
          <button className="btn btn-ghost btn-sm"
                  onClick={() => { setQ(""); setPage(1); }}>清掉筛选</button>
        )}
        <select className="input" style={{ maxWidth: 130 }} value={size}
                onChange={(e) => { setSize(Number(e.target.value)); setPage(1); }}>
          {PAGE_SIZES.map((n) => <option key={n} value={n}>每页 {n} 条</option>)}
        </select>
      </div>

      {kind === "elder" ? (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>姓名</th><th>称呼</th><th>床号</th><th>年龄</th><th>照护等级</th><th>备注</th><th>操作</th></tr></thead>
            <tbody>
              {(slice as Person[]).map((p) => (
                <tr key={p.id}>
                  <td>
                    <span className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
                      <ElderAvatar name={p.preferred_name || p.name} seed={p.id} size={28} />
                      <strong>{p.name}</strong>
                    </span>
                  </td>
                  <td>{p.preferred_name || "—"}</td>
                  <td>{p.bed_no ? <StatusBadge tone="brand">{p.bed_no} 床</StatusBadge> : "—"}</td>
                  <td>{p.birth_year ? `${new Date().getFullYear() - p.birth_year} 岁` : "—"}</td>
                  <td>{p.care_level ? <StatusBadge tone="warn">{p.care_level}</StatusBadge> : "—"}</td>
                  <td className="muted">{p.note || "—"}</td>
                  <td>
                    <button className="btn btn-ghost btn-sm" onClick={() => onEdit(p)}>编辑</button>
                  </td>
                </tr>
              ))}
              {slice.length === 0 && <tr><td colSpan={7} className="muted">没有匹配的档案。</td></tr>}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>用户名</th><th>显示名</th><th>角色</th><th>状态</th><th>创建时间</th><th>操作</th></tr></thead>
            <tbody>
              {(slice as Account[]).map((a) => (
                <tr key={a.id}>
                  <td><code>{a.username}</code></td>
                  <td>
                    <span className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
                      <ElderAvatar name={a.display_name || a.username} seed={a.username} size={28} />
                      <span>{a.display_name || "—"}</span>
                    </span>
                  </td>
                  <td><StatusBadge tone={a.role === "admin" ? "brand" : "muted"}>{a.role === "admin" ? "管理员" : "护理员"}</StatusBadge></td>
                  <td><StatusBadge tone={a.status === "active" ? "ok" : "muted"}>{a.status === "active" ? "在用" : (a.status || "—")}</StatusBadge></td>
                  <td className="muted">{a.created_at ? a.created_at.slice(0, 16).replace("T", " ") : "—"}</td>
                  <td>
                    <button className="btn btn-ghost btn-sm" onClick={onGotoAccounts}>去账号里改</button>
                  </td>
                </tr>
              ))}
              {slice.length === 0 && <tr><td colSpan={6} className="muted">没有匹配的护理员。</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      <div className="row" style={{ marginTop: 14, flexWrap: "wrap", gap: 8 }}>
        <button className="btn btn-ghost btn-sm" disabled={cur <= 1} onClick={() => setPage(1)}>第一页</button>
        <button className="btn btn-ghost btn-sm" disabled={cur <= 1} onClick={() => setPage(cur - 1)}>上一页</button>
        <span className="muted" style={{ alignSelf: "center", fontSize: 13 }}>第 {cur} / {pages} 页</span>
        <button className="btn btn-ghost btn-sm" disabled={cur >= pages} onClick={() => setPage(cur + 1)}>下一页</button>
        <button className="btn btn-ghost btn-sm" disabled={cur >= pages} onClick={() => setPage(pages)}>最后一页</button>
      </div>
    </div>
  );
}
