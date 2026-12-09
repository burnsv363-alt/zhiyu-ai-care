"use client";

import { useCallback, useEffect, useState } from "react";
import { api, errText, type TracesPage } from "../../lib/api";

const MODE_LABEL: Record<string, string> = {
  model_fallback: "通用常识兜底",
  kb_online: "知识库 + 模型",
  kb_offline: "知识库原文",
  net_online: "联网 + 模型",
  net_offline: "联网摘要",
  doc_online: "上传资料 + 模型",
  doc_offline: "上传资料原文",
  refused: "拒答",
};

const FALLBACK_LABEL: Record<string, string> = {
  switch_off: "模型开关是关的",
  model_unavailable: "模型没就绪",
  model_error: "模型调用失败",
};

const PAGE_SIZES = [15, 20, 50, 100] as const;

const FILTERS: Array<{ id: string; label: string }> = [
  { id: "", label: "全部" },
  { id: "model", label: "用了模型" },
  { id: "fallback", label: "退过兜底" },
  { id: "kb_online", label: "知识库+模型" },
  { id: "kb_offline", label: "知识库原文" },
  { id: "refused", label: "拒答" },
  { id: "net_online", label: "联网+模型" },
];

function pct(x: number): string {
  return Math.round(x * 100) + "%";
}

export default function TraceAdmin() {
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(15);
  const [filter, setFilter] = useState("");
  const [data, setData] = useState<TracesPage | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (p: number, s: number, m: string) => {
    setBusy(true);
    setErr("");
    try {
      setData(await api.traces(p, s, m || undefined));
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => { void load(page, size, filter); }, [load, page, size, filter]);

  const total = data?.total ?? 0;
  const pages = data?.pages ?? 1;
  const ov = data?.overall;

  return (
    <>
      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="k">问答调用链（每问一条：检索命中几条、模型真用上没有、卡在哪一步）</div>
          <span className="chip">共 {ov?.n ?? 0} 条</span>
        </div>
        <p className="muted mt-0 mb-3 text-sm">
          这不是聊天记录，是「这次是怎么答出来的」。问答正文与出处留在「留痕」里；这里只看路径与耗时，
          用来回答两件事：知识库到底命中没有、模型到底省没省下来。
        </p>
        <div className="usage-kpi">
          <div className="usage-kpi-cell">
            <div className="usage-kpi-label">知识库命中率</div>
            <div className="usage-kpi-num">{pct(ov?.kb_hit_rate ?? 0)}</div>
            <div className="usage-kpi-hint">问到库里有的东西，能不能找出来</div>
          </div>
          <div className="usage-kpi-cell">
            <div className="usage-kpi-label">模型参与率</div>
            <div className="usage-kpi-num">{pct(ov?.model_rate ?? 0)}</div>
            <div className="usage-kpi-hint">其余走原文摘录或拒答</div>
          </div>
          <div className="usage-kpi-cell">
            <div className="usage-kpi-label">平均耗时</div>
            <div className="usage-kpi-num">{ov?.latency ?? 0}<span className="text-sm"> ms</span></div>
            <div className="usage-kpi-hint">从进来到返回</div>
          </div>
          <div className="usage-kpi-cell">
            <div className="usage-kpi-label">模型异常退兜底</div>
            <div className="usage-kpi-num">{pct(ov?.fallback_rate ?? 0)}</div>
            <div className="usage-kpi-hint">0% 即调用零失败；异常或关开关时自动退原文</div>
          </div>
        </div>
      </div>

      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="k">逐条明细</div>
          <span className="chip">共 {total} 条 · 第 {page}/{pages} 页</span>
        </div>
        <div className="row mb-3">
          {FILTERS.map((f) => (
            <button key={f.id || "all"} className={"chip-btn" + (filter === f.id ? " on" : "")}
                    onClick={() => { setFilter(f.id); setPage(1); }}>{f.label}</button>
          ))}
          <select className="input w-xs" value={size} aria-label="每页条数"
                  onChange={(e) => { setSize(Number(e.target.value)); setPage(1); }}>
            {PAGE_SIZES.map((n) => <option key={n} value={n}>每页 {n} 条</option>)}
          </select>
          <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => void load(page, size, filter)}>刷新</button>
        </div>

        {err && <p className="err-line" role="alert">{err}</p>}
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr><th>时间</th><th>谁</th><th>问的</th><th>走的路</th><th>命中</th><th>耗时</th><th>拒答 / 兜底说明</th></tr>
            </thead>
            <tbody>
              {(data?.traces ?? []).map((t) => (
                <tr key={t.id}>
                  <td className="muted">{t.created_at.slice(0, 19).replace("T", " ")}</td>
                  <td>{t.actor}</td>
                  <td style={{ maxWidth: 300, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                      title={t.question}>{t.question}</td>
                  <td><span className={"tr-mode" + (t.mode === "refused" ? " bad" : "")}>{MODE_LABEL[t.mode] ?? t.mode}</span></td>
                  <td className="muted">
                    {t.hits_n > 0 ? t.hits_n + " 条·最高 " + (t.top_score ?? 0).toFixed(2) : "—"}
                  </td>
                  <td className="muted">{t.latency_ms ?? "—"} ms</td>
                  <td className="muted" style={{ maxWidth: 240, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                      title={t.fallback ? (FALLBACK_LABEL[t.fallback] ?? t.fallback) : (t.refused_reason || "")}>
                    {t.fallback ? (FALLBACK_LABEL[t.fallback] ?? t.fallback) : (t.refused_reason || "—")}
                  </td>
                </tr>
              ))}
              {data && data.traces.length === 0 && (
                <tr><td colSpan={7} className="muted">这个筛选下还没有记录。去「智能问答」问一句，这里就会多一行。</td></tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="row mt-3">
          <button className="btn btn-ghost btn-sm" disabled={page <= 1 || busy} onClick={() => setPage(1)}>第一页</button>
          <button className="btn btn-ghost btn-sm" disabled={page <= 1 || busy} onClick={() => setPage((p) => Math.max(1, p - 1))}>上一页</button>
          <span className="muted text-sm">第 {page} / {pages} 页</span>
          <button className="btn btn-ghost btn-sm" disabled={page >= pages || busy} onClick={() => setPage((p) => p + 1)}>下一页</button>
          <button className="btn btn-ghost btn-sm" disabled={page >= pages || busy} onClick={() => setPage(pages)}>最后一页</button>
        </div>
      </div>
    </>
  );
}
