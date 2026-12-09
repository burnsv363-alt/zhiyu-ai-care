"use client";

import { useEffect, useState } from "react";
import { api, errText, type KbPersonal, type Person } from "../../lib/api";
import { ElderAvatar, Skeleton, StatusBadge } from "../ui";

/** 每位老人的个人知识库视图（实时聚合档案、已确认做法、已验证案例与近期记录）。 */
export default function PersonalKb({ persons }: { persons: Person[] }) {
  const [pid, setPid] = useState(persons[0]?.id ?? "");
  const [data, setData] = useState<KbPersonal | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    if (!pid) return;
    setLoading(true);
    setErr("");
    api.kbPersonal(pid)
      .then(setData)
      .catch((e) => { setData(null); setErr(errText(e)); })
      .finally(() => setLoading(false));
  }, [pid]);

  const current = persons.find((p) => p.id === pid);

  return (
    <>
      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="k">选一位老人，看他/她的个人知识库</div>
          <StatusBadge tone="brand">问答时会用到这些</StatusBadge>
        </div>
        <div className="row">
          {current && <ElderAvatar name={current.preferred_name || current.name} seed={current.id} size={34} />}
          <select className="input w-sm" value={pid} aria-label="选择老人" onChange={(e) => setPid(e.target.value)}>
            {persons.map((p) => (
              <option key={p.id} value={p.id}>
                {p.preferred_name || p.name}（{p.bed_no || "无床号"}）
              </option>
            ))}
          </select>
          {data && (
            <span className="chip">
              已确认做法 {data.counts.tips} · 已验证案例 {data.counts.cases} · 最近记录 {data.counts.recent}
            </span>
          )}
        </div>
        {err && <p className="err-line mt-2" role="alert">{err}</p>}
      </div>

      {loading && <div className="mt-3"><Skeleton card lines={4} /></div>}

      {!loading && data && (
        <>
          <div className="card" data-zone="admin">
            <div className="card-head"><div className="k">档案要点</div><StatusBadge tone="ok">改档案即同步</StatusBadge></div>
            <div className="table-wrap">
              <table className="table">
                <tbody>
                  {Object.entries(data.profile).map(([k, v]) => (
                    <tr key={k}><th className="w-xs">{k}</th><td>{v || "—"}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card" data-zone="review">
            <div className="card-head"><div className="k">已确认的做法（锦囊）</div><span className="chip">{data.tips.length} 条</span></div>
            {data.tips.length === 0 && <p className="muted mb-0">还没有确认过的做法。</p>}
            {data.tips.map((t, i) => (
              <div className="tip-row" key={i}>
                <p className="m-0 fw-600">{t.content}</p>
                <p className="muted mt-1 text-xs">
                  适用：{t.conditions || "—"} · 不适用：{t.exclusions || "—"} · 确认于 {String(t.confirmed_at).slice(0, 16).replace("T", " ")}
                </p>
              </div>
            ))}
          </div>

          <div className="card" data-zone="review">
            <div className="card-head"><div className="k">已验证的案例（话 → 意思 → 做法 → 结果）</div><span className="chip">{data.cases.length} 条</span></div>
            {data.cases.length === 0 && <p className="muted mb-0">还没有已验证的案例。</p>}
            {data.cases.map((c, i) => (
              <div className="tip-row" key={i}>
                <p className="m-0">
                  <span className="chip">{c.intent_category}</span> 「{c.expression}」→ {c.intent_detail || c.intent_category}
                </p>
                <p className="muted mt-1 text-xs">做法：{c.action} · 结果：{c.outcome || "—"}</p>
              </div>
            ))}
          </div>

          <div className="card" data-zone="admin">
            <div className="card-head"><div className="k">最近记录（问答的即时上下文）</div><span className="chip">{data.recent.length} 条</span></div>
            {data.recent.length === 0 && <p className="muted mb-0">这位老人今天还没有记录。</p>}
            {data.recent.map((r, i) => (
              <p key={i} className="muted mt-1 mb-0 text-sm">
                {String(r.ts).slice(5, 16).replace("T", " ")} · {r.kind} · {r.action}
                {r.followup ? ` · 待跟进：${r.followup}` : ""}
              </p>
            ))}
          </div>
        </>
      )}
    </>
  );
}
