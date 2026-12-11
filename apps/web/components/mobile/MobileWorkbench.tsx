"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Toast } from "antd-mobile";
import {
  api, errText, isApiError, type CaseRow, type FamilyVoice, type IntentMatch, type VoiceMeta,
} from "../../lib/api";
import { setTtsEngineReady, speakForPerson, stopAllSpeech } from "../../lib/tts";
import { QUICK_TAGS } from "../../lib/mobile";
import { usePersons } from "../../lib/usePersons";
import ElderPicker from "./ElderPicker";
import MicButton from "./MicButton";
import FeedbackSheet from "./FeedbackSheet";
import VoiceCallOverlay from "./VoiceCallOverlay";
import WorkbenchTurnList, { type WorkbenchSrc, type WorkbenchTurn } from "./WorkbenchTurnList";
import { BrandLogo, IconFlask, IconHands, IconPhone, IconSpeaker, IconSpeakerOff } from "../Icon";
import { Skeleton } from "../ui";

/** 快捷标签是"一个词"，对话助手要"一句话"才接得住。 */
const QUICK_SAY: Record<string, string> = {
  拒食: "他不想吃饭",
  翻身: "该给他翻身了",
  想起身: "他想坐起来",
  说冷: "他说冷",
  不肯吃药: "他不肯吃药",
  想回家: "他想回家",
};

type Src = WorkbenchSrc;
type Turn = WorkbenchTurn;

function uid() {
  return Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
}

const AUTO_SPEAK_KEY = "zhiyu.workbench.autoSpeak.v1";

/** 停止当前正在播放的亲情音色或浏览器朗读。 */
function stopSpeak() {
  stopAllSpeech();
}

/** 递一句话给下面那张卡片用：不喊人、不弹窗，滚到能看到的地方。 */
function key(prefix: string) {
  return prefix + "-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 8);
}

type FeedbackPhase = null | "sheet";

export default function MobileWorkbench() {
  const router = useRouter();
  const { persons, personId, selectPerson, ready, err: personsErr } = usePersons();

  /** 对话流：每一轮是「她说了什么」+ 「系统回什么」，不在页面顶部堆一次性卡片。 */
  const [turns, setTurns] = useState<Turn[]>([]);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [callOpen, setCallOpen] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const autoSpeakRef = useRef(true);

  useEffect(() => {
    try {
      const saved = localStorage.getItem(AUTO_SPEAK_KEY);
      if (saved === "0") {
        autoSpeakRef.current = false;
        setAutoSpeak(false);
      }
    } catch { /* 忽略 */ }
    return () => { stopSpeak(); };
  }, []);

  function toggleAutoSpeak() {
    const next = !autoSpeakRef.current;
    autoSpeakRef.current = next;
    setAutoSpeak(next);
    try { localStorage.setItem(AUTO_SPEAK_KEY, next ? "1" : "0"); } catch { /* 忽略 */ }
    if (!next) {
      stopSpeak();
      Toast.show({ content: "已关闭自动朗读" });
    } else {
      Toast.show({ content: "已开启自动朗读" });
    }
  }

  // 记下结果（意图反馈）：绑定具体点击那一轮的文本、语音置信度与答复动作
  const [match, setMatch] = useState<IntentMatch | null>(null);
  const [targetTurn, setTargetTurn] = useState<Turn | null>(null);
  const [fbPhase, setFbPhase] = useState<FeedbackPhase>(null);
  const [fbKind, setFbKind] = useState<"action_eval" | "intent_correction">("action_eval");
  const [cat, setCat] = useState("");
  const [satisfied, setSatisfied] = useState<boolean | null>(null);
  const [actualCat, setActualCat] = useState("");
  const [note, setNote] = useState("");
  const [checked, setChecked] = useState(false);
  const [readbackOk, setReadbackOk] = useState(false);
  const [readbackPrompt, setReadbackPrompt] = useState("");
  const [draftCase, setDraftCase] = useState<CaseRow | null>(null);

  const lock = useRef(false);
  const endRef = useRef<HTMLDivElement | null>(null);
  const [today, setToday] = useState<Array<{ ts: string; label: string; text: string; href?: string }>>([]);
  const [familyVoice, setFamilyVoice] = useState<FamilyVoice | null>(null);

  const person = persons.find((p) => p.id === personId) ?? null;
  /** 称呼与代词按档案性别走，别把李师傅叫成"她"。 */
  const pr = person && /男/.test(person.gender ?? "") ? "他" : "她";

  useEffect(() => {
    setTurns([]); setMatch(null); setTargetTurn(null); setErr(""); setTyped("");
    setDraftCase(null); setFbPhase(null); setReadbackOk(false); setReadbackPrompt("");
  }, [personId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns, busy]);

  useEffect(() => {
    if (!personId) { setToday([]); setFamilyVoice(null); return; }
    let alive = true;
    api.voiceStatus()
      .then((st) => {
        if (alive) setTtsEngineReady(Boolean(st.tts_available));
      })
      .catch(() => { if (alive) setTtsEngineReady(false); });
    api.familyVoices(personId)
      .then((res) => {
        if (!alive) return;
        const active = res.voices.find((v) => v.consent_status === "given" && v.has_audio) ?? null;
        setFamilyVoice(active);
      })
      .catch(() => { if (alive) setFamilyVoice(null); });
    Promise.all([api.events(personId), api.handover(personId), api.intentCases(personId)])
      .then(([ev, ho, cs]) => {
        if (!alive) return;
        const rows: Array<{ ts: string; label: string; text: string; href?: string }> = [];
        const e0 = ev.events[0];
        if (e0) rows.push({ ts: e0.ts.slice(11, 16), label: "今天记的", text: e0.action, href: "/m/record" });
        const f0 = ho.open_followups[0];
        if (f0) rows.push({ ts: f0.followup_due ? f0.followup_due.slice(5) : "待办", label: "交接挂着", text: f0.action, href: "/m/takeover" });
        const c0 = cs.items.find((c) => c.status === "confirmed");
        if (c0) rows.push({ ts: c0.updated_at.slice(5, 10), label: "最近帮忙", text: c0.action });
        setToday(rows.slice(0, 3));
      })
      .catch(() => { if (alive) setToday([]); });
    return () => { alive = false; };
  }, [personId]);

  /** 上一轮说过什么：让模型接得住"那她刚才说冷"这种追问。 */
  const historyContext = useCallback(() => {
    const done = turns.filter((t) => t.answer);
    if (done.length === 0) return "";
    return done.slice(-3)
      .map((t) => "老人：" + t.text + "；回应：" + t.answer!.reply.slice(0, 60))
      .join(" / ")
      .slice(0, 280);
  }, [turns]);

  /** 说一句就发一条：语音采用、打字发送、点快捷标签，全走这一条路。 */
  async function send(text: string, src: Src, turnMeta: VoiceMeta = { confidence: null, low_confidence: false }) {
    const q = text.trim();
    if (!q || lock.current || !personId) return;
    lock.current = true; setBusy(true); setErr("");
    const id = uid();
    const context = historyContext();
    setTurns((old) => [...old, { id, src, text: q, meta: turnMeta, answer: null, err: "" }]);
    setTyped("");
    try {
      const r = await api.chatAsk({ person_id: personId, text: q, context });
      setTurns((old) => old.map((t) => (t.id === id ? { ...t, answer: r } : t)));
      if (autoSpeakRef.current && typeof window !== "undefined") {
        void speakForPerson(personId, [r.reply, ...r.actions.slice(0, 2)].join("。"), {
          voiceId: familyVoice?.id,
          preferFamilyVoice: r.risk !== "L1" && Boolean(familyVoice),
        });
      }
    } catch (e) {
      const msg = errText(e);
      setTurns((old) => old.map((t) => (t.id === id ? { ...t, err: msg } : t)));
      setErr(msg);
    } finally {
      lock.current = false; setBusy(false);
    }
  }

  function adoptVoice(text: string, m: VoiceMeta) {
    void send(text, "voice", m);
  }

  /** 记下结果：锁定点击的那一轮话语与答复动作，不误取末轮数据。 */
  async function openFeedback(turn: Turn) {
    if (lock.current || !personId) return;
    if (match && targetTurn?.id === turn.id) {
      setFbPhase("sheet"); setFbKind("action_eval"); setSatisfied(null);
      setChecked(false); setReadbackOk(false); setReadbackPrompt(""); setActualCat(""); setNote(""); setDraftCase(null);
      return;
    }
    lock.current = true; setBusy(true); setErr("");
    try {
      const m = await api.intentMatch({
        person_id: personId, transcript: turn.text, confidence: turn.meta.confidence,
        low_confidence: turn.meta.low_confidence, context: historyContext(),
      });
      setMatch(m); setTargetTurn(turn);
      setCat(m.intent_candidates[0]?.category_id ?? "");
      setFbPhase("sheet"); setFbKind("action_eval"); setSatisfied(null);
      setChecked(false); setReadbackOk(false); setReadbackPrompt(""); setActualCat(""); setNote(""); setDraftCase(null);
    } catch (e) {
      setErr(errText(e));
    } finally {
      lock.current = false; setBusy(false);
    }
  }

  const actionText = useCallback((turn: Turn | null) => {
    const a = turn?.answer;
    if (!a) return "";
    return [a.reply, ...a.actions].join("；").slice(0, 400);
  }, []);

  async function saveFeedback() {
    if (lock.current || !match || !targetTurn || !checked || !personId) return;
    if (fbKind === "action_eval" && satisfied === null) { Toast.show({ content: "先选一下老人的反应" }); return; }
    if (fbKind === "intent_correction" && !actualCat) { Toast.show({ content: "选一个实际意图" }); return; }
    if (readbackPrompt && !readbackOk) { Toast.show({ content: "请先确认关键动作词无误" }); return; }
    lock.current = true; setBusy(true); setErr("");
    try {
      const observed = note.trim() || (satisfied === true ? "好一些了" : satisfied === false ? "没明显变化" : "（意图纠正）");
      const s = await api.intentSession({
        person_id: personId, transcript: targetTurn.text, confidence: targetTurn.meta.confidence,
        low_confidence: targetTurn.meta.low_confidence,
        category_id: cat || (match.intent_candidates[0]?.category_id ?? ""), intent_detail: "",
        selected_tip_ids: [], selected_case_ids: [], idempotency_key: key("is"),
      });
      const act = actionText(targetTurn);
      const r = await api.intentFeedback({
        person_id: personId, session_id: s.session_id, kind: fbKind,
        action: act,
        observed_text: observed, readback_ok: readbackOk, confirmed: true,
        ...(fbKind === "intent_correction"
          ? { guessed_category: cat || s.category_id, actual_category: actualCat }
          : { satisfied: satisfied === true }),
        idempotency_key: key("cf"),
      });
      setDraftCase(r.draft_case ?? null);
      setFbPhase(null); setChecked(false); setReadbackOk(false); setReadbackPrompt(""); setNote("");
      Toast.show({ content: fbKind === "intent_correction" ? "已记下，感谢纠正" : "已记录老人的反应" });
    } catch (e) {
      if (isApiError(e) && e.status === 409) {
        setReadbackPrompt(e.message);
        setReadbackOk(false);
        return;
      }
      setErr(errText(e));
    } finally {
      lock.current = false; setBusy(false);
    }
  }

  async function confirmDraft(ok: boolean) {
    if (!draftCase) return;
    try {
      await api.intentConfirmCase(draftCase.case_id, {
        confirmed: true, source_updated_at: draftCase.updated_at, retire: !ok,
      });
      Toast.show({ content: ok ? "已存入这位老人的案例库" : "已放弃（留痕不删）" });
      setDraftCase(null);
    } catch (e) { setErr(errText(e)); }
  }

  return (
    <>
      <div className="m2-header">
        <span className="m2-brand"><BrandLogo size={30} /><span>智语</span></span>
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <button type="button" className="m2-call-btn" disabled={!person}
                  aria-label="开启床旁免提语音通话"
                  onClick={() => { stopSpeak(); setCallOpen(true); }}>
            <IconPhone size={15} />
            <span>通话</span>
          </button>
          <button className="m2-icon-btn" aria-label={autoSpeak ? "关掉自动朗读" : "打开自动朗读"}
                  data-on={autoSpeak} onClick={toggleAutoSpeak}>
            {autoSpeak ? <IconSpeaker size={19} /> : <IconSpeakerOff size={19} />}
          </button>
          <button className="m2-icon-btn" aria-label="接手信息" onClick={() => router.push("/m/takeover")}><IconHands size={19} /></button>
          <button className="m2-icon-btn" aria-label="练习沙箱" onClick={() => router.push("/m/sandbox")}><IconFlask size={19} /></button>
        </div>
      </div>

      {(err || personsErr) && <p className="m2-err" role="alert">{err || personsErr}</p>}
      {!ready && (
        <div className="m2-skel-wrap">
          <Skeleton card lines={4} />
        </div>
      )}
      {ready && persons.length === 0 && (
        <div className="m2-empty">还没有老人档案<br />请管理员在管理台建档</div>
      )}

      {ready && persons.length > 0 && (
        <>
          <div className="m2-chatpage">
          <ElderPicker persons={persons} personId={personId} onChange={selectPerson} />

          <div className="m2-flow">
            <WorkbenchTurnList
              person={person}
              pr={pr}
              today={today}
              turns={turns}
              draftCase={draftCase}
              onNavigate={(href) => router.push(href)}
              familyVoice={familyVoice}
              onSend={(text, src, meta) => void send(text, src, meta)}
              onSpeak={(text, preferFamily = true) => {
                void speakForPerson(personId, text, {
                  voiceId: familyVoice?.id,
                  preferFamilyVoice: preferFamily && Boolean(familyVoice),
                  onStart: (mode, label) => {
                    if (mode === "family") {
                      Toast.show({ content: `正在用「${label || familyVoice?.relation_label || "亲情"}」音色播报` });
                    }
                  },
                });
              }}
              onOpenFeedback={(t) => void openFeedback(t)}
              onConfirmDraft={(ok) => void confirmDraft(ok)}
            />
            <div ref={endRef} />
          </div>

          <div className="m2-chips">
            {QUICK_TAGS.map((t) => (
              <button key={t} disabled={busy} onClick={() => void send(QUICK_SAY[t] ?? t, "quick")}>{t}</button>
            ))}
          </div>

          <div className="m2-composer">
            <MicButton compact disabled={busy} personId={personId} onAdopt={adoptVoice} />
            <textarea className="m2-input" rows={1} value={typed} maxLength={500}
                      placeholder={busy ? "正在想…" : "说一句，或者打字"}
                      onChange={(e) => setTyped(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(typed, "staff"); }
                      }} />
            <button className="m2-send" disabled={busy || !typed.trim()} onClick={() => void send(typed, "staff")}>发送</button>
          </div>
          </div>
        </>
      )}

      <FeedbackSheet
        open={fbPhase === "sheet"}
        busy={busy}
        match={match}
        fbKind={fbKind}
        setFbKind={setFbKind}
        actualCat={actualCat}
        setActualCat={setActualCat}
        satisfied={satisfied}
        setSatisfied={setSatisfied}
        note={note}
        setNote={setNote}
        readbackPrompt={readbackPrompt}
        readbackOk={readbackOk}
        setReadbackOk={setReadbackOk}
        checked={checked}
        setChecked={setChecked}
        onClose={() => setFbPhase(null)}
        onSave={() => void saveFeedback()}
      />

      {person && (
        <VoiceCallOverlay
          open={callOpen}
          person={person}
          pr={pr}
          initialContext={historyContext()}
          onTurnSync={({ text, answer, meta }) => {
            setTurns((old) => [...old, { id: uid(), src: "voice", text, meta, answer, err: "" }]);
          }}
          onClose={() => setCallOpen(false)}
        />
      )}
    </>
  );
}
