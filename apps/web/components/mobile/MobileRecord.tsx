"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Popup, Switch, Toast } from "antd-mobile";
import { api, errText, type DraftCard, type EventItem } from "../../lib/api";
import { usePersons } from "../../lib/usePersons";
import ElderPicker from "./ElderPicker";
import MobileAppBar from "./MobileAppBar";
import MicButton from "./MicButton";

const CATEGORIES = ["医疗", "生活", "情绪", "其他"] as const;

function timeOf(ts: string) {
  return ts.slice(11, 16);
}

export default function MobileRecord() {
  const { persons, personId, selectPerson, ready, err: personsErr } = usePersons();

  const [events, setEvents] = useState<EventItem[]>([]);
  const [drafts, setDrafts] = useState<Array<DraftCard & { draft_id: string }>>([]);
  const [err, setErr] = useState("");

  const [action, setAction] = useState("");
  const [category, setCategory] = useState<string>("生活");
  const [followupOn, setFollowupOn] = useState(false);
  const [followupText, setFollowupText] = useState("");
  const [due, setDue] = useState("");
  const [escalated, setEscalated] = useState(false);
  const [busy, setBusy] = useState(false);
  const [highlight, setHighlight] = useState("");
  const prevIds = useRef<string[]>([]);

  const [pending, setPending] = useState<{ card: DraftCard; draftId: string } | null>(null);
  const [readbackOk, setReadbackOk] = useState(false);

  const load = useCallback(async (pid: string, useHighlight = false) => {
    if (!pid) return;
    const r = await api.events(pid);
    setEvents(r.events);
    setDrafts(r.drafts);
    if (useHighlight) {
      const before = new Set(prevIds.current);
      const fresh = r.events.find((e) => !before.has(e.id));
      if (fresh) {
        setHighlight(fresh.id);
        window.setTimeout(() => setHighlight(""), 1600);
      }
    }
    prevIds.current = r.events.map((e) => e.id);
  }, []);

  useEffect(() => {
    if (!personId) return;
    setAction(""); setFollowupOn(false); setDue(""); setEscalated(false); setCategory("生活"); setErr("");
    prevIds.current = [];
    load(personId).catch((e) => setErr(errText(e)));
  }, [personId, load]);

  async function draftAndRead() {
    if (!action.trim() || busy || !personId) return;
    setBusy(true); setErr("");
    try {
      const r = await api.eventDraft({
        person_id: personId, action: action.trim(), category,
        followup_due: followupOn && due ? due : undefined,
        followup_escalated: followupOn && escalated,
      });
      setPending({ card: r.card, draftId: r.draft_id });
      setReadbackOk(!r.card.readback.needed);
    } catch (e) { setErr(errText(e)); }
    finally { setBusy(false); }
  }

  async function confirmDraft(draftId: string) {
    if (busy) return;
    setBusy(true); setErr("");
    try {
      const r = await api.eventConfirm({
        draft_id: draftId,
        readback_ok: readbackOk,
        followup: followupOn ? (followupText.trim() || action.trim()) : undefined,
      });
      Toast.show({ content: "已记下，交接时下一班能看到" });
      setPending(null); setAction(""); setFollowupOn(false); setFollowupText(""); setDue(""); setEscalated(false);
      await load(personId, true);
      if (r.risk.length > 0) {
        Toast.show({ content: "这条提到身体风险，请立刻找现场人员确认", duration: 4000 });
      }
    } catch (e) { setErr(errText(e)); }
    finally { setBusy(false); }
  }

  const person = persons.find((p) => p.id === personId) ?? null;

  return (
    <>
      <MobileAppBar title="记一笔" back={false} />
      {(err || personsErr) && <p className="m2-err" role="alert">{err || personsErr}</p>}
      {!ready && <div className="m2-empty">正在加载…</div>}
      {ready && persons.length === 0 && <div className="m2-empty">还没有老人档案</div>}

      {ready && persons.length > 0 && (
        <>
          <div style={{ marginTop: 12 }}>
            <ElderPicker persons={persons} personId={personId} onChange={selectPerson} />
          </div>
          <p className="m2-sub" style={{ marginTop: 8 }}>写你看到的、听到的，一句话也行</p>

          <div className="m2-card">
            <label className="m2-label" htmlFor="m-rec-action">发生了什么</label>
            <textarea id="m-rec-action" className="m2-input" rows={3} maxLength={2000} value={action}
                      onChange={(e) => setAction(e.target.value)}
                      placeholder="例如：晚上不吃降压药，说会咳嗽睡不着觉" />
            {/* 语音就地：按住说一句，直接落到这段文字里，不用先开弹层再录 */}
            <div className="m2-inline-mic">
              <MicButton compact personId={personId} disabled={busy}
                         onAdopt={(text) => setAction((old) => (old.trim() ? old.trim() + "；" + text : text))} />
              <span className="tip">按住说一句，松手就填进上面；说错了可以直接改字</span>
            </div>
            <label className="m2-label">分类</label>
            <div className="m2-seg" role="radiogroup" aria-label="事件分类">
              {CATEGORIES.map((c) => (
                <button key={c} type="button" data-on={category === c} onClick={() => setCategory(c)}>{c}</button>
              ))}
            </div>
            <div className="m2-list-item" style={{ marginTop: 6 }}>
              <span className="l"><span className="t">需要跟进</span><span className="s">交班时下一班能看到</span></span>
              <Switch checked={followupOn} onChange={setFollowupOn} />
            </div>
            {followupOn && (
              <>
                <label className="m2-label" htmlFor="m-rec-followup">需要跟进什么</label>
                <input id="m-rec-followup" className="m2-input" maxLength={200} value={followupText}
                       onChange={(e) => setFollowupText(e.target.value)}
                       placeholder="不填则按上面的记录交给下一班" />
                <label className="m2-label" htmlFor="m-rec-due">最晚什么时候办</label>
                <input id="m-rec-due" className="m2-input" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
                <div className="m2-list-item">
                  <span className="l"><span className="t">已报告医生/护士</span></span>
                  <Switch checked={escalated} onChange={setEscalated} />
                </div>
              </>
            )}
            <button className="m2-primary-btn" style={{ marginTop: 16 }} disabled={busy || !action.trim()}
                    onClick={() => void draftAndRead()}>{busy ? "保存中…" : "记下来"}</button>
          </div>

          <div className="m2-sec">今天的记录</div>
          <div className="m2-card" style={{ marginTop: 8 }}>
            {drafts.map((d) => (
              <div key={d.draft_id} className="m2-list-item">
                <span className="l">
                  <span className="t">{d.action}</span>
                  <span className="s">待确认 · {d.category}</span>
                </span>
                <button className="m2-secondary-btn" style={{ minHeight: 36, padding: "0 12px", fontSize: 13 }}
                        onClick={() => { setPending({ card: d, draftId: d.draft_id }); setReadbackOk(!d.readback.needed); }}>
                  去确认
                </button>
              </div>
            ))}
            {events.length === 0 && drafts.length === 0 && <div className="m2-empty">今天还没有记录。写一句试试，交班时下一班就能看到。</div>}
            {events.map((e) => (
              <div key={e.id} className={`m2-event${e.alert === 1 ? " alert" : ""}${highlight === e.id ? " fresh" : ""}`}>
                <div className="row1">{e.action}</div>
                <div className="row2">{timeOf(e.ts)} · {e.category}{e.followup ? " · 待跟进" : ""}</div>
                {e.alert === 1 && e.alert_words.length > 0 && (
                  <div className="danger"><span className="danger-tag">注意</span>{e.alert_words.join("、")} — 请先找现场人员</div>
                )}
              </div>
            ))}
          </div>
        </>
      )}

      <Popup className="m2-popup" visible={!!pending} position="bottom" closeOnMaskClick={false}
             bodyStyle={{ borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: "18px 16px 24px" }}>
        {pending && (
          <>
            <div style={{ fontWeight: 700, fontSize: 16 }}>核对一下再保存</div>
            <p className="m2-sub" style={{ margin: "6px 0 10px" }}>
              {pending.card.readback.needed ? pending.card.readback.question : "确认没问题就保存。"}
            </p>
            <div className="m2-card" style={{ marginTop: 0 }}>
              <div style={{ fontWeight: 600 }}>{pending.card.action}</div>
              {pending.card.readback.verbs.length > 0 && (
                <p className="m2-sub" style={{ marginTop: 6 }}>关键动作：{pending.card.readback.verbs.join("、")}</p>
              )}
              {pending.card.risk.length > 0 && (
                <p className="m2-err" style={{ marginTop: 6 }}><span className="danger-tag">注意</span>提到身体风险，保存后请立刻找现场人员。</p>
              )}
            </div>
            <label style={{ display: "flex", gap: 8, alignItems: "center", margin: "14px 0", fontSize: 13, color: "var(--m-sub)" }}>
              <input type="checkbox" checked={readbackOk} onChange={(e) => setReadbackOk(e.target.checked)} />
              我核对无误
            </label>
            <div className="m2-sheet-actions">
              <button className="m2-secondary-btn" onClick={() => setPending(null)}>先不存</button>
              <button className="m2-primary-btn" disabled={!readbackOk || busy}
                      onClick={() => void confirmDraft(pending.draftId)}>保存</button>
            </div>
          </>
        )}
      </Popup>
    </>
  );
}