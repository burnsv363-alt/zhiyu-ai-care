"use client";

import { useCallback, useEffect, useState } from "react";
import { Toast } from "antd-mobile";
import { api, errText, type TakeoverView } from "../../lib/api";
import { displayName } from "../../lib/mobile";
import { usePersons } from "../../lib/usePersons";

import ElderPicker from "./ElderPicker";
import MobileAppBar from "./MobileAppBar";

export default function MobileTakeover() {
  const { persons, personId, selectPerson, err: personsErr } = usePersons();
  const [view, setView] = useState<TakeoverView | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (pid: string) => {
    if (!pid) return;
    try { setView(await api.takeover(pid)); } catch (e) { setErr(errText(e)); }
  }, []);

  useEffect(() => { setView(null); void load(personId); }, [personId, load]);

  async function claim(eventId: string) {
    if (busy) return;
    setBusy(true);
    try { await api.handoverClaim(eventId); Toast.show({ content: "已认领" }); await load(personId); }
    catch (e) { setErr(errText(e)); }
    finally { setBusy(false); }
  }

  async function close(eventId: string) {
    if (busy) return;
    setBusy(true);
    try { await api.followupClose(eventId); Toast.show({ content: "已办结" }); await load(personId); }
    catch (e) { setErr(errText(e)); }
    finally { setBusy(false); }
  }

  const person = persons.find((p) => p.id === personId) ?? null;

  return (
    <>
      <MobileAppBar title="接手信息" />
      {(err || personsErr) && <p className="m2-err" role="alert">{err || personsErr}</p>}
      {persons.length > 0 && (
        <ElderPicker persons={persons} personId={personId} onChange={selectPerson} />
      )}
      <h1 className="m2-h1" style={{ fontSize: 26 }}>{displayName(person)}</h1>
      {!view && person && <div className="m2-empty">正在加载…</div>}

      {view && (
        <>
          <div className="m2-card">
            <div className="m2-card-title">照护背景</div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              {[
                view.person.birth_year ? `${new Date().getFullYear() - view.person.birth_year} 岁` : "",
                view.person.care_level ? `护理等级 ${view.person.care_level}` : "",
                view.person.dysphagia && view.person.dysphagia !== "无" ? `吞咽${view.person.dysphagia}` : "",
                view.person.diet_taboo ? `忌口：${view.person.diet_taboo}` : "",
                view.person.allergies ? `过敏：${view.person.allergies}` : "",
                ...(view.person.history ?? []),
              ].filter(Boolean).map((x) => (
                <span key={x} className="m2-tag" style={{ cursor: "default" }}>{x}</span>
              ))}
              {!view.person.birth_year && !view.person.history?.length && !view.person.diet_taboo && (
                <span className="m2-sub">档案还没填背景，可请管理员补全</span>
              )}
            </div>
          </div>

          <div className="m2-card">
            <div className="m2-card-title">待跟进（{view.open_followups.length}）</div>
            {view.open_followups.length === 0 && <div className="m2-empty">没有待跟进的事</div>}
            {view.open_followups.map((f) => (
              <div key={f.event_id} className="m2-list-item" style={{ alignItems: "flex-start", flexDirection: "column" }}>
                <div style={{ width: "100%", display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span className="l">
                    <span className="t">{f.action}</span>
                    <span className="s">
                      {f.followup_due ? `截止 ${f.followup_due} · ` : ""}
                      {f.followup_escalated === 1 ? "已报告医生 · " : ""}
                      {f.claimed_by ? `已认领（${f.claimed_by}）` : "未认领"}
                      {f.alert === 1 && f.alert_words.length > 0 ? ` · 危险词：${f.alert_words.join("、")}` : ""}
                    </span>
                  </span>
                </div>
                <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                  {!f.claimed_by && <button className="m2-secondary-btn" style={{ minHeight: 34, fontSize: 13 }} onClick={() => void claim(f.event_id)}>认领</button>}
                  <button className="m2-primary-btn" style={{ minHeight: 34, fontSize: 13, width: 92 }} onClick={() => void close(f.event_id)}>办结</button>
                </div>
              </div>
            ))}
          </div>

          <div className="m2-card">
            <div className="m2-card-title">已验证的做法</div>
            {(() => {
              const seen = new Set<string>();
              const rows = [
                ...view.top_cases.map((c) => ({ k: c.case_id, t: c.action, s: `当时：${c.expression}${c.outcome ? ` · 结果：${c.outcome}` : ""}` })),
                ...view.verified_tips.map((t) => ({ k: t.tip_id, t: t.content, s: t.stop_when ? `不舒服就停：${t.stop_when}` : "" })),
              ].filter((x) => { if (seen.has(x.t)) return false; seen.add(x.t); return true; });
              if (rows.length === 0) return <div className="m2-empty">还没有这位老人的经验记录</div>;
              return rows.slice(0, 6).map((x) => (
                <div key={x.k} className="m2-list-item">
                  <span className="l"><span className="t">{x.t}</span>{x.s && <span className="s">{x.s}</span>}</span>
                </div>
              ));
            })()}
          </div>

          <div className="m2-card">
            <div className="m2-card-title">今天的记录</div>
            {view.events.length === 0 && <div className="m2-empty">今天还没有记录</div>}
            {view.events.slice(0, 8).map((e) => (
              <div key={e.id} className={`m2-list-item${e.alert === 1 ? " alert" : ""}`}>
                <span className="l">
                  <span className="t">{e.action}</span>
                  <span className="s">{e.ts.slice(11, 16)} · {e.category}</span>
                </span>
              </div>
            ))}
          </div>
        </>
      )}
    </>
  );
}