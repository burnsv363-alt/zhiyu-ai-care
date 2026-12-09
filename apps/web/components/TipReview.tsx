"use client";

import { useCallback, useEffect, useState } from "react";
import { api, errText, type Person, type Tip, type TipVersion } from "../lib/api";
import { IconBadge, IconSprout, IconFolder } from "./Icon";
import { IllustAllClear } from "./ui/Illustrations";

function statusLabel(s: Tip["status"]) {
  return { confirmed: "已核实", pending: "待核实", paused: "已暂停", retired: "已废弃" }[s];
}

export default function TipReview({ persons }: { persons: Person[] }) {
  const [personId, setPersonId] = useState("");
  const [pending, setPending] = useState<Array<Tip & { person_name: string }>>([]);
  const [tips, setTips] = useState<Tip[]>([]);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const [review, setReview] = useState<Tip | null>(null);
  const [conditions, setConditions] = useState("");
  const [exclusions, setExclusions] = useState("");
  const [reviewed, setReviewed] = useState(false);
  const [restore, setRestore] = useState(false);

  const [versionsFor, setVersionsFor] = useState<string | null>(null);
  const [versions, setVersions] = useState<TipVersion[]>([]);

  const reload = useCallback(async (pid: string) => {
    const t = await api.tips(pid);
    setTips(t.items);
    setNote(t.note);
    api.tipsPending().then((r) => setPending(r.items)).catch(() => setPending([]));
  }, []);

  useEffect(() => {
    api.tipsPending().then((r) => setPending(r.items)).catch(() => setPending([]));
  }, []);

  useEffect(() => {
    if (!personId) return;
    setVersionsFor(null);
    setErr("");
    setMsg("");
    reload(personId).catch((e) => setErr(errText(e)));
  }, [personId, reload]);

  async function run(fn: () => Promise<unknown>, okMsg: string) {
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      await fn();
      setMsg(okMsg);
      await reload(personId);
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  function openReview(t: Tip) {
    setReview(t);
    setConditions(t.conditions);
    setExclusions(t.exclusions);
    setReviewed(false);
    setRestore(t.status === "paused" || t.status === "retired");
  }

  async function showVersions(tid: string) {
    if (versionsFor === tid) {
      setVersionsFor(null);
      return;
    }
    try {
      const v = await api.tipVersions(tid);
      setVersions(v.versions);
      setVersionsFor(tid);
    } catch (e) {
      setErr(errText(e));
    }
  }

  const person = persons.find((p) => p.id === personId);

  return (
    <section className="rise rise-2">
      <div className="card" data-zone="review">
        <div className="card-head">
          <div className="card-title"><span className="icon-badge ib-amber"><IconSprout /></span><div className="k" style={{ marginBottom: 0 }}>待复核队列（全老人）</div></div>
          <span className="chip">{pending.length} 条待审</span>
        </div>
        {pending.length === 0 && (
          <div className="empty" style={{ padding: "24px 16px" }}>
            <IllustAllClear size={76} />
            <span>没有待复核的新做法，护理员在工作台提出后会出现在这里。</span>
          </div>
        )}
        {pending.map((t) => (
          <div className="tip-row" key={t.tip_id}>
            <p style={{ margin: 0 }}>
              <span className="chip" data-status="pending">待核实</span>{" "}
              <strong>{t.person_name}</strong> · {t.content}
            </p>
            <p className="muted" style={{ margin: "4px 0 0", fontSize: 12 }}>来源：{t.source} · {t.created_by} 提出</p>
            <button className="btn btn-ghost btn-sm" style={{ marginTop: 6 }}
                    onClick={() => { setPersonId(t.person_id); openReview(t); }}>去复核</button>
          </div>
        ))}
      </div>
      <div className="card" data-zone="admin">
        <div className="card-title"><span className="icon-badge ib-sky"><IconFolder /></span><div className="k" style={{ marginBottom: 0 }}>选择老人</div></div>
        <select className="input" style={{ maxWidth: 360 }} value={personId}
                onChange={(e) => { setPersonId(e.target.value); setReview(null); }}>
          <option value="">先选择</option>
          {persons.map((p) => (
            <option key={p.id} value={p.id}>{p.preferred_name || p.name}{p.bed_no ? `（${p.bed_no} 床）` : ""}</option>
          ))}
        </select>
      </div>

      {personId && (
        <>
          <div className="card" data-zone="review">
            <div className="card-head">
              <div className="card-title"><span className="icon-badge ib-amber"><IconBadge /></span><div className="k">{person?.preferred_name || person?.name} 的做法库</div></div>
              <span className="chip">{tips.filter((t) => t.status === "confirmed").length} 条已核实</span>
            </div>
            {tips.length === 0 && (
              <div className="empty"><span className="empty-mark ib-sage"><IconSprout /></span>还没有做法记录。护理员在工作台「记一笔·交班」里提出新做法，这里复核。</div>
            )}
            {tips.map((t) => (
              <div className="tip-row" key={t.tip_id}>
                <p>
                  <span className="chip" data-status={t.status}>{statusLabel(t.status)}</span>{" "}
                  {t.content}
                </p>
                <p className="muted">
                  来源：{t.source} · {t.created_by} 提出
                  {t.reviewed_by ? ` · ${t.reviewed_by} 最近核实（${t.reviewed_at?.slice(0, 16).replace("T", " ")}）` : ""}
                </p>
                {t.conditions && <p className="muted">适用：{t.conditions}</p>}
                {t.exclusions && <p className="muted">不适用：{t.exclusions}</p>}
                <div className="row" style={{ marginTop: 8 }}>
                  <button className="btn btn-ghost" style={{ minHeight: 38, padding: "6px 14px", fontSize: 13 }}
                          onClick={() => openReview(t)}>
                    {t.status === "paused" || t.status === "retired" ? "恢复 / 继续暂停" : "复核 / 暂停"}
                  </button>
                  <button className="btn btn-ghost" style={{ minHeight: 38, padding: "6px 14px", fontSize: 13 }}
                          onClick={() => void showVersions(t.tip_id)}>
                    {versionsFor === t.tip_id ? "收起历史" : "版本历史"}
                  </button>
                </div>
                {versionsFor === t.tip_id && (
                  <div style={{ marginTop: 8, background: "var(--surface-2)", borderRadius: 10, padding: "10px 14px" }}>
                    {versions.map((v) => (
                      <p key={v.id} className="muted" style={{ margin: "4px 0" }}>
                        {v.created_at.slice(0, 16).replace("T", " ")} · {v.actor}
                        {v.status === "confirmed" ? " 确认有条件使用" : " 暂停"}（{v.note}）
                        {v.conditions ? ` · 适用：${v.conditions}` : ""}
                        {v.exclusions ? ` · 不适用：${v.exclusions}` : ""}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          {review && (
            <div className="card" data-zone="review" style={{ borderColor: "var(--amber)" }}>
              <div className="card-title" style={{ marginBottom: 8 }}><span className="icon-badge ib-amber"><IconBadge /></span><div className="k" style={{ marginBottom: 0 }}>人工复核：{review.content}</div></div>
              <p className="muted">点确认不等于证明有效。请先核实来源和现场情境——这只是对这位老人的有条件做法。</p>
              <label className="label" style={{ marginTop: 0 }}>什么情况下适用</label>
              <input className="input" maxLength={500} value={conditions}
                     onChange={(e) => setConditions(e.target.value)} placeholder="例如：她已经坐在餐桌旁，现场没有不适" />
              <label className="label">什么情况下不能用（没有已知项也要写明）</label>
              <input className="input" maxLength={500} value={exclusions}
                     onChange={(e) => setExclusions(e.target.value)} placeholder="例如：她摇头、推开勺子时停止" />
              <label style={{ display: "flex", gap: 8, margin: "14px 0", cursor: "pointer", alignItems: "flex-start" }}>
                <input type="checkbox" style={{ marginTop: 3, width: 17, height: 17, accentColor: "var(--brand)" }}
                       checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />
                <span className="muted">我已核对来源、条件与限制，这是我的人工判断</span>
              </label>
              {(review.status === "paused" || review.status === "retired") && (
                <label style={{ display: "flex", gap: 8, margin: "0 0 14px", cursor: "pointer", alignItems: "flex-start" }}>
                  <input type="checkbox" style={{ marginTop: 3, width: 17, height: 17, accentColor: "var(--brand)" }}
                         checked={restore} onChange={(e) => setRestore(e.target.checked)} />
                  <span className="muted">明确恢复为有条件使用（不勾则只能继续暂停）</span>
                </label>
              )}
              <div className="row">
                <button className="btn btn-main"
                        disabled={busy || !reviewed || !conditions.trim() || !exclusions.trim()}
                        onClick={() => void run(async () => {
                          await api.reviewTip(review.tip_id, {
                            status: "confirmed", reviewed, source_updated_at: review.updated_at,
                            conditions, exclusions, restore,
                          });
                          setReview(null);
                        }, review.status === "paused" || review.status === "retired" ? "已明确恢复" : "已确认有条件使用")}>
                  确认有条件使用
                </button>
                <button className="btn btn-ghost" disabled={busy || !reviewed}
                        onClick={() => void run(async () => {
                          await api.reviewTip(review.tip_id, {
                            status: "paused", reviewed, source_updated_at: review.updated_at,
                            conditions: "", exclusions: "",
                          });
                          setReview(null);
                        }, "已暂停")}>暂停这条</button>
                <button className="btn btn-ghost" onClick={() => setReview(null)}>取消</button>
              </div>
            </div>
          )}
        </>
      )}
      {err && <p className="err-line" role="alert">{err}</p>}
      {msg && <p className="ok-line" role="status">{msg}</p>}
    </section>
  );
}