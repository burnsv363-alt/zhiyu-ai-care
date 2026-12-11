"use client";

import { useEffect, useRef, useState } from "react";
import { Toast } from "antd-mobile";
import { api, errText, isApiError, type ChatAnswer, type Person, type VoiceMeta } from "../../lib/api";
import { ContinuousVoiceListener, micErrorText } from "../../lib/voice";
import { speakForPerson, stopAllSpeech } from "../../lib/tts";
import { displayName } from "../../lib/mobile";
import { BrandLogo, IconCheck, IconMic, IconPhoneOff, IconSpeaker, IconSpeakerOff, IconWarn } from "../Icon";
import { ElderAvatar } from "../ui";

type CallPhase = "connecting" | "listening" | "hearing" | "thinking" | "speaking" | "mic_off" | "summary" | "error";

interface CallTurn {
  text: string;
  answer: ChatAnswer;
}

function fmtTime(sec: number): string {
  const m = Math.floor(sec / 60).toString().padStart(2, "0");
  const s = (sec % 60).toString().padStart(2, "0");
  return `${m}:${s}`;
}

function buildSummaryDraft(person: Person, turns: CallTurn[]): string {
  const name = displayName(person);
  const parts = turns.slice(-3).map((t) => {
    const firstAct = t.answer.actions[0] ?? t.answer.reply.slice(0, 32);
    return `表达「${t.text.slice(0, 28)}」→ ${firstAct.slice(0, 36)}`;
  });
  return `【床旁语音沟通】${name}：${parts.join("；")}`.slice(0, 260);
}

/** 床旁免提语音通话舱：与全站暖心人文颐养风一致，支持播报静音、硬件闭麦、自动断句与挂断自动起草记录。 */
export default function VoiceCallOverlay({
  open,
  person,
  pr,
  initialContext,
  onTurnSync,
  onClose,
}: {
  open: boolean;
  person: Person;
  pr: string;
  initialContext: string;
  onTurnSync: (turn: { text: string; answer: ChatAnswer; meta: VoiceMeta }) => void;
  onClose: () => void;
}) {
  const [phase, setPhase] = useState<CallPhase>("connecting");
  const [level, setLevel] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [speakerMuted, setSpeakerMuted] = useState(false);
  const [micMuted, setMicMuted] = useState(false);
  const [hint, setHint] = useState("正在连接本机语音引擎…");
  const [errMsg, setErrMsg] = useState("");
  const [turns, setTurns] = useState<CallTurn[]>([]);
  const [liveUserText, setLiveUserText] = useState("");

  // 挂断后自动生成的「记一笔」草稿状态
  const [draftId, setDraftId] = useState("");
  const [draftText, setDraftText] = useState("");
  const [draftBusy, setDraftBusy] = useState(false);
  const [needReadback, setNeedReadback] = useState(false);
  const [readbackQ, setReadbackQ] = useState("");
  const [readbackOk, setReadbackOk] = useState(false);

  const activeRef = useRef(false);
  const speakerMutedRef = useRef(false);
  const micMutedRef = useRef(false);
  const phaseRef = useRef<CallPhase>("connecting");
  const listenerRef = useRef<ContinuousVoiceListener | null>(null);
  const turnsRef = useRef<CallTurn[]>([]);
  const speakTimerRef = useRef<number | null>(null);
  const clockRef = useRef<number | null>(null);
  const onTurnSyncRef = useRef(onTurnSync);
  onTurnSyncRef.current = onTurnSync;

  function setPhaseSync(next: CallPhase) {
    phaseRef.current = next;
    setPhase(next);
  }

  function clearSpeech() {
    if (speakTimerRef.current !== null) {
      window.clearTimeout(speakTimerRef.current);
      speakTimerRef.current = null;
    }
    stopAllSpeech();
  }

  function releaseHardware() {
    activeRef.current = false;
    clearSpeech();
    if (clockRef.current !== null) {
      window.clearInterval(clockRef.current);
      clockRef.current = null;
    }
    listenerRef.current?.stop();
    listenerRef.current = null;
    setLevel(0);
  }

  function resumeListening(nextHint = "正在聆听，直接开口说话…") {
    if (!activeRef.current) return;
    if (micMutedRef.current) {
      listenerRef.current?.setPaused(true);
      listenerRef.current?.setMicTrackEnabled(false);
      setPhaseSync("mic_off");
      setHint("麦克风已关闭，点击「开麦」恢复聆听");
      return;
    }
    listenerRef.current?.setMicTrackEnabled(true);
    setPhaseSync("listening");
    setHint(nextHint);
    listenerRef.current?.setPaused(false);
  }

  function speakReply(ans: ChatAnswer) {
    if (!activeRef.current) return;
    if (speakerMutedRef.current) {
      clearSpeech();
      resumeListening("已静音展示回复，继续说即可…");
      return;
    }
    const text = [ans.reply, ...ans.actions.slice(0, 2)].join("。");
    const synth = typeof window !== "undefined" ? window.speechSynthesis : null;
    if (!synth || !text) {
      resumeListening("已回复，继续说或点挂断保存记录");
      return;
    }
    clearSpeech();
    listenerRef.current?.setPaused(true);
    setPhaseSync("speaking");
    setHint(ans.risk === "L1" ? "紧急提示播报中 · 点圆球打断或点左下角静音" : "语音播报中 · 点圆球可随时打断");

    const finish = () => {
      if (speakTimerRef.current !== null) {
        window.clearTimeout(speakTimerRef.current);
        speakTimerRef.current = null;
      }
      if (!activeRef.current) return;
      if (phaseRef.current !== "speaking") return;
      window.setTimeout(() => {
        if (activeRef.current && phaseRef.current === "speaking") {
          resumeListening("播报完了，您继续说…");
        }
      }, 260);
    };

    void speakForPerson(person.id, text.slice(0, 260), {
      rate: ans.risk === "L1" ? 1.04 : 0.98,
      preferFamilyVoice: ans.risk !== "L1",
      onStart: (mode, label) => {
        if (mode === "family" && activeRef.current && phaseRef.current === "speaking") {
          setHint(`正在用「${label || "亲情"}」音色播报 · 点圆球可随时打断`);
        }
      },
      onEnd: finish,
    });

    const maxMs = Math.min(28000, Math.max(4500, text.length * 360));
    speakTimerRef.current = window.setTimeout(finish, maxMs);
  }

  async function processUtterance(wav: Blob) {
    if (!activeRef.current) return;
    setPhaseSync("thinking");
    setHint("本机正在听写…");
    try {
      const tr = await api.voiceTranscribe(wav);
      if (!activeRef.current) return;
      const said = (tr.text ?? "").trim();
      if (said.length < 2) {
        resumeListening("刚才声音较轻没听清，您再说一句…");
        return;
      }
      setLiveUserText(said);
      setHint("结合档案整理回应…");

      const recentCtx = turnsRef.current
        .slice(-3)
        .map((t) => `老人：${t.text}；回应：${t.answer.reply.slice(0, 50)}`)
        .join(" / ");
      const ctx = [initialContext, recentCtx].filter(Boolean).join(" / ").slice(0, 200);

      const ans = await api.chatAsk({ person_id: person.id, text: said, context: ctx });
      if (!activeRef.current) return;

      const meta: VoiceMeta = { confidence: tr.confidence ?? null, low_confidence: Boolean(tr.low_confidence) };
      const nextTurn: CallTurn = { text: said, answer: ans };
      turnsRef.current = [...turnsRef.current, nextTurn];
      setTurns(turnsRef.current);
      onTurnSyncRef.current({ text: said, answer: ans, meta });
      speakReply(ans);
    } catch (e) {
      if (!activeRef.current) return;
      setHint(`本轮未识别成功（${errText(e)}），继续说即可`);
      window.setTimeout(() => {
        if (activeRef.current) resumeListening("请再说一遍…");
      }, 900);
    }
  }

  useEffect(() => {
    if (!open) return;
    activeRef.current = true;
    speakerMutedRef.current = false;
    micMutedRef.current = false;
    turnsRef.current = [];
    setTurns([]);
    setSpeakerMuted(false);
    setMicMuted(false);
    setElapsed(0);
    setLiveUserText("");
    setErrMsg("");
    setDraftId("");
    setDraftText("");
    setNeedReadback(false);
    setReadbackQ("");
    setReadbackOk(false);
    setPhaseSync("connecting");
    setHint("正在开启本机免提麦克风…");

    const listener = new ContinuousVoiceListener();
    listenerRef.current = listener;

    void listener.start({
      onLevel: (rms) => {
        if (activeRef.current) setLevel(rms);
      },
      onSpeechStart: () => {
        if (!activeRef.current) return;
        setPhaseSync("hearing");
        setHint("正在收音，说完停顿 1 秒自动发给助手…");
      },
      onUtterance: (wav) => {
        void processUtterance(wav);
      },
    }).then(() => {
      if (!activeRef.current) {
        listener.stop();
        return;
      }
      clockRef.current = window.setInterval(() => {
        setElapsed((s) => s + 1);
      }, 1000);
      resumeListening("已接通，直接开口说话即可（无需按住）");
    }).catch((e) => {
      if (!activeRef.current) return;
      setPhaseSync("error");
      setErrMsg(micErrorText(e));
      setHint("未能打开麦克风");
    });

    return () => {
      releaseHardware();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, person.id]);

  /** 播报声音静音：立即停掉正在播报的语音，并静默后续回复（只看文字）。 */
  function toggleSpeakerMute() {
    if (!activeRef.current) return;
    const next = !speakerMutedRef.current;
    speakerMutedRef.current = next;
    setSpeakerMuted(next);
    if (next) {
      clearSpeech();
      Toast.show({ content: "已静音，回复仅文字展示" });
      if (phaseRef.current === "speaking") {
        resumeListening("已静音播报，您继续说…");
      }
    } else {
      Toast.show({ content: "已恢复语音播报" });
    }
  }

  /** 麦克风开关：硬件音轨 + 监听双暂停，真正不收音。 */
  function toggleMicMute() {
    if (!activeRef.current) return;
    const next = !micMutedRef.current;
    micMutedRef.current = next;
    setMicMuted(next);
    if (next) {
      listenerRef.current?.setPaused(true);
      listenerRef.current?.setMicTrackEnabled(false);
      if (phaseRef.current === "listening" || phaseRef.current === "hearing") {
        setPhaseSync("mic_off");
        setHint("麦克风已闭麦，点「开麦」恢复聆听");
      }
      Toast.show({ content: "已闭麦" });
    } else {
      listenerRef.current?.setMicTrackEnabled(true);
      if (phaseRef.current === "mic_off") {
        resumeListening("已开麦，直接开口说话…");
      }
      Toast.show({ content: "已开麦" });
    }
  }

  function handleOrbTap() {
    if (!activeRef.current) return;
    if (phaseRef.current === "speaking") {
      clearSpeech();
      resumeListening("已打断播报，请继续说…");
      return;
    }
    if (phaseRef.current === "hearing") {
      listenerRef.current?.flushNow();
      return;
    }
    if (phaseRef.current === "mic_off") {
      toggleMicMute();
    }
  }

  async function hangup() {
    const history = [...turnsRef.current];
    releaseHardware();
    if (history.length === 0) {
      onClose();
      return;
    }
    const summary = buildSummaryDraft(person, history);
    setDraftText(summary);
    setPhaseSync("summary");
    setDraftBusy(true);
    try {
      const r = await api.eventDraft({
        person_id: person.id,
        action: summary,
        kind: "其他",
        source: "床旁语音通话",
      });
      setDraftId(r.draft_id);
      setNeedReadback(r.card.readback.needed);
      setReadbackQ(r.card.readback.question);
      setReadbackOk(!r.card.readback.needed);
    } catch (e) {
      setErrMsg(errText(e));
    } finally {
      setDraftBusy(false);
    }
  }

  async function confirmSummaryRecord() {
    const clean = draftText.trim();
    if (!clean || draftBusy) return;
    setDraftBusy(true);
    setErrMsg("");
    try {
      let id = draftId;
      if (!id) {
        const d = await api.eventDraft({ person_id: person.id, action: clean, kind: "其他", source: "床旁语音通话" });
        id = d.draft_id;
        setDraftId(id);
      }
      await api.eventConfirm({
        draft_id: id,
        readback_ok: readbackOk,
        edits: { action: clean },
      });
      Toast.show({ content: "通话摘要已记入今日护理记录" });
      onClose();
    } catch (e) {
      if (isApiError(e) && e.status === 409) {
        setNeedReadback(true);
        setReadbackQ(e.message);
        setReadbackOk(false);
        return;
      }
      setErrMsg(errText(e));
    } finally {
      setDraftBusy(false);
    }
  }

  if (!open) return null;

  const latest = turns[turns.length - 1] ?? null;
  const isL1 = latest?.answer.risk === "L1";
  const barScale = Math.min(1, level * 16);

  return (
    <div className={"m2-call" + (isL1 && phase !== "summary" ? " is-l1" : "")} role="dialog" aria-modal="true" aria-label="床旁免提语音通话">
      <div className="m2-call-top">
        <div className="m2-call-elder">
          <ElderAvatar name={displayName(person)} seed={person.id} size={38} />
          <div>
            <div className="m2-call-name">
              <span>{displayName(person)}</span>
              {person.bed_no ? <span className="m2-call-bed">{person.bed_no} 床</span> : null}
            </div>
            <div className="m2-call-privacy">本机免提识别 · 音频不出院 · 挂断即释麦</div>
          </div>
        </div>
        {phase !== "summary" && (
          <span className="m2-call-timer">
            <span className="m2-call-live-dot" aria-hidden="true" />
            {fmtTime(elapsed)}
          </span>
        )}
      </div>

      {/* 档案高危速览 + 快捷闭麦控制 */}
      {phase !== "summary" && (
        <div className="m2-call-meta-row">
          <div className="m2-call-caution">
            {person.dysphagia && person.dysphagia !== "无" && <span className="warn">吞咽：{person.dysphagia}</span>}
            {person.allergies && person.allergies !== "无" && <span className="rose">过敏：{person.allergies}</span>}
          </div>
          <button
            type="button"
            className="m2-call-mic-pill"
            data-off={micMuted}
            onClick={toggleMicMute}
          >
            <IconMic size={13} />
            <span>{micMuted ? "已闭麦 · 点此开麦" : "收音中 · 点此闭麦"}</span>
          </button>
        </div>
      )}

      {phase === "summary" ? (
        <div className="m2-call-summary">
          <div className="m2-call-sum-head">
            <BrandLogo size={26} />
            <div>
              <div className="t">通话结束 · 一键生成今日护理记录</div>
              <div className="s">共完成 {turns.length} 轮对话，AI 已起草摘要，请您核对后确认落库</div>
            </div>
          </div>

          <label className="m2-label" htmlFor="call-draft-text">记录内容（可直接微调）</label>
          <textarea
            id="call-draft-text"
            className="m2-input"
            rows={4}
            maxLength={400}
            value={draftText}
            onChange={(e) => setDraftText(e.target.value)}
          />

          {needReadback && (
            <div className="m2-alert-card warn mt-2">
              <div className="t">关键动作回读核对</div>
              <div>{readbackQ || "内容涉及吃/喝/药/摔/疼等关键动作，请核对属实后再保存。"}</div>
              <label className="check-row mt-2">
                <input type="checkbox" checked={readbackOk} onChange={(e) => setReadbackOk(e.target.checked)} />
                我已核对无误，以上属实
              </label>
            </div>
          )}

          {errMsg && <p className="m2-err" role="alert">{errMsg}</p>}

          <div className="m2-sheet-actions mt-3">
            <button type="button" className="m2-secondary-btn" onClick={onClose}>暂不记录</button>
            <button
              type="button"
              className="m2-primary-btn"
              disabled={draftBusy || !draftText.trim() || (needReadback && !readbackOk)}
              onClick={() => void confirmSummaryRecord()}
            >
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <IconCheck size={16} />
                {draftBusy ? "保存中…" : "确认记入记录"}
              </span>
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="m2-call-stage">
            {phase === "error" ? (
              <div className="m2-call-card l1">
                <div className="m2-call-card-hd"><IconWarn size={18} /><span>无法开启免提麦克风</span></div>
                <p className="m2-call-reply">{errMsg}</p>
              </div>
            ) : latest ? (
              <div className={"m2-call-card" + (isL1 ? " l1" : "")}>
                <div className="m2-call-card-hd">
                  {isL1 ? <IconWarn size={18} /> : <BrandLogo size={20} />}
                  <span>{isL1 ? "先别动，按这个来（紧急 L1）" : "可以这样回应"}</span>
                  <span className={"m2-ai-tag" + (isL1 ? " l1" : "")} style={{ marginLeft: "auto" }}>
                    {isL1 ? "紧急 L1" : `第 ${turns.length} 轮`}
                  </span>
                </div>
                <div className="m2-call-said">刚才说：「{latest.text}」</div>
                <p className="m2-call-reply">{latest.answer.reply}</p>
                {latest.answer.actions.length > 0 && (
                  <ol className="m2-call-steps">
                    {latest.answer.actions.map((a) => <li key={a}>{a}</li>)}
                  </ol>
                )}
              </div>
            ) : (
              <div className="m2-call-empty">
                <BrandLogo size={38} />
                <div className="m2-call-empty-title">免提已就绪，直接开口说话</div>
                <p>
                  双手照护{displayName(person)}时无需按住手机：说出{pr}刚才说了什么，停顿 1 秒自动听写并语音回复，挂断后自动起草今日护理记录。
                </p>
                {liveUserText && <div className="m2-call-said">识别中：「{liveUserText}」</div>}
              </div>
            )}
          </div>

          <div className="m2-call-dock-wrap">
            <div className="m2-call-status">{hint}</div>
            <div className="m2-call-dock">
              <button
                type="button"
                className="m2-call-side"
                data-on={speakerMuted}
                aria-label={speakerMuted ? "恢复语音播报" : "静音语音播报"}
                onClick={toggleSpeakerMute}
              >
                {speakerMuted ? <IconSpeakerOff size={21} /> : <IconSpeaker size={21} />}
                <span>{speakerMuted ? "已静音" : "静音"}</span>
              </button>

              <button
                type="button"
                className="m2-call-orb"
                data-phase={phase}
                aria-label={phase === "speaking" ? "打断播报" : phase === "hearing" ? "说完了立即发送" : "语音状态"}
                onClick={handleOrbTap}
                style={{ transform: phase === "hearing" ? `scale(${1 + barScale * 0.12})` : undefined }}
              >
                {phase === "hearing" || phase === "speaking" ? (
                  <span className="m2-wave-bars" aria-hidden="true">
                    {[0.5, 0.9, 1.0, 0.85, 0.55].map((k, i) => (
                      <span
                        key={i}
                        style={{
                          height: phase === "speaking"
                            ? `${10 + ((i % 2) * 8)}px`
                            : `${Math.max(7, Math.round(7 + barScale * 20 * k))}px`,
                        }}
                      />
                    ))}
                  </span>
                ) : (
                  <IconMic size={26} />
                )}
                <span className="m2-call-orb-lbl">
                  {phase === "speaking" ? "点我打断" : phase === "hearing" ? "点我发送" : phase === "thinking" ? "思考中" : phase === "mic_off" ? "已闭麦" : "聆听中"}
                </span>
              </button>

              <button
                type="button"
                className="m2-call-hangup"
                aria-label="挂断通话"
                onClick={() => void hangup()}
              >
                <IconPhoneOff size={21} />
                <span>{turns.length > 0 ? "挂断记账" : "挂断"}</span>
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
