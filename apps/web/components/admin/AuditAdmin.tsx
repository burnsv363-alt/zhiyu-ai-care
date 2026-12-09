"use client";

import { useCallback, useEffect, useState } from "react";
import { api, errText, type AuditPage } from "../../lib/api";
import { labelFor } from "../../lib/auditLabels";

const PAGE_SIZES = [15, 20, 50, 100] as const;

export default function AuditAdmin() {
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(15);
  const [q, setQ] = useState("");
  const [applied, setApplied] = useState("");
  const [data, setData] = useState<AuditPage | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (p: number, s: number, query: string) => {
    setBusy(true);
    setErr("");
    try {
      setData(await api.audit({ page: p, page_size: s, q: query || undefined }));
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => { void load(page, size, applied); }, [load, page, size, applied]);

  const total = data?.total ?? 0;
  const pages = data?.pages ?? 1;

  return (
    <div className="card" data-zone="admin">
      <div className="card-head">
        <div className="k">操作留痕（问责用，含操作人；聚合统计见使用概览）</div>
        <span className="chip">共 {total} 条 · 第 {page}/{pages} 页</span>
      </div>
      <div className="row mb-3">
        <input className="input w-sm" placeholder="搜操作人 / 动作 / 对象" aria-label="搜索留痕"
               value={q} onChange={(e) => setQ(e.target.value)}
               onKeyDown={(e) => { if (e.key === "Enter") { setPage(1); setApplied(q.trim()); } }} />
        <button className="btn btn-ghost btn-sm" onClick={() => { setPage(1); setApplied(q.trim()); }}>搜索</button>
        {applied && (
          <button className="btn btn-ghost btn-sm" onClick={() => { setQ(""); setApplied(""); setPage(1); }}>清掉筛选</button>
        )}
        <select className="input w-xs" value={size} aria-label="每页条数"
                onChange={(e) => { setSize(Number(e.target.value)); setPage(1); }}>
          {PAGE_SIZES.map((n) => <option key={n} value={n}>每页 {n} 条</option>)}
        </select>
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => void load(page, size, applied)}>刷新</button>
      </div>

      {err && <p className="err-line" role="alert">{err}</p>}
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>时间</th><th>谁</th><th>做了什么</th><th>对象</th><th>变化</th></tr></thead>
          <tbody>
            {(data?.audit ?? []).map((a) => (
              <tr key={a.id}>
                <td className="muted">{a.ts.slice(0, 19).replace("T", " ")}</td>
                <td>{a.actor}</td>
                <td>{labelFor(a.action)}</td>
                <td className="muted" title={a.target_raw ?? a.target}>{a.target_label ?? a.target}</td>
                <td className="muted">{[a.before_label ?? a.before, a.after_label ?? a.after].filter(Boolean).join(" → ") || "—"}</td>
              </tr>
            ))}
            {data && data.audit.length === 0 && (
              <tr><td colSpan={5} className="muted">没有匹配的留痕。</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="row mt-3">
        <button className="btn btn-ghost btn-sm" disabled={busy || page <= 1} onClick={() => setPage(1)}>首页</button>
        <button className="btn btn-ghost btn-sm" disabled={busy || page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>上一页</button>
        <span className="muted text-sm">{page} / {pages}</span>
        <button className="btn btn-ghost btn-sm" disabled={busy || page >= pages} onClick={() => setPage((p) => Math.min(pages, p + 1))}>下一页</button>
        <button className="btn btn-ghost btn-sm" disabled={busy || page >= pages} onClick={() => setPage(pages)}>末页</button>
      </div>
    </div>
  );
}
