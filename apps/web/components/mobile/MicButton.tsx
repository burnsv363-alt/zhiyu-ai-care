"use client";

import { useEffect, useRef, useState } from "react";
import { Popup, Toast } from "antd-mobile";
import { api, errText, isApiError, type VoiceMeta } from "../../lib/api";
import { MAX_RECORD_SECONDS, MicRecorder, micErrorText } from "../../lib/voice";
import { IconMic, IconSpark } from "../Icon";

type Phase = "idle" | "recording" | "transcribing" | "review";

/** 按住说话：松手即识别，转写走本机语音服务；识别结果必须人工核对后才被采用。 */
export default function MicButton({ onAdopt, disabled, personId, compact }: {
  onAdopt: (text: string, meta: VoiceMeta) => void;
  disabled?: boolean;
  personId?: string;
  /** 紧凑形态：塞进输入条，只留一个圆形按钮，不占纵向空间 */
  compact?: boolean;
}) {
  const [mode, setMode] = useState<"elder" | "relay">("relay");
  const [elderOk, setElderOk] = useState(false);
  const [gateNote, setGateNote] = useState("");

  useEffect(() => {
    if (!personId) { setElderOk(false); setMode("relay"); setGateNote(""); return; }
    let alive = true;
    api.elderGate(personId)
      .then((g) => {
        if (!alive) return;
        setElderOk(g.allowed);
        setMode(g.allowed ? "elder" : "relay");
        setGateNote(g.allowed ? "" : g.reasons.join("；") || "未完成语音授权");
      })
      .catch(() => { if (alive) { setElderOk(false); setMode("relay"); } });
    return () => { alive = false; };
  }, [personId]);
  const [phase, setPhase] = useState<Phase>("idle");
  const [seconds, setSeconds] = useState(0);
  const [level, setLevel] = useState(0);
  const [text, setText] = useState("");
  const [meta, setMeta] = useState<VoiceMeta>({ confidence: null, low_confidence: false });
  const [llmAvailable, setLlmAvailable] = useState(false);
  const [llmSuggestion, setLlmSuggestion] = useState("");
  const [llmReason, setLlmReason] = useState("");
  const [llmModel, setLlmModel] = useState("");
  const [polishing, setPolishing] = useState(false);
  const [cancelSwipe, setCancelSwipe] = useState(false);
  const [err, setErr] = useState("");
  const recorder = useRef<MicRecorder | null>(null);
  const tick = useRef<number | null>(null);
  const holding = useRef(false);
  const startY = useRef(0);
  const cancelSwipeRef = useRef(false);
  const finishRef = useRef<() => void>(() => {});

  useEffect(() => () => {
    recorder.current?.cancel();
    if (tick.current !== null) window.clearInterval(tick.current);
  }, []);

  function stopTick() {
    if (tick.current !== null) { window.clearInterval(tick.current); tick.current = null; }
  }

  async function start() {
    if (disabled || recorder.current) return;
    setErr("");
    const rec = new MicRecorder();
    recorder.current = rec;
    try {
      await rec.start(setLevel, () => finishRef.current());
      setPhase("recording");
      setSeconds(0);
      tick.current = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    } catch (e) {
      recorder.current = null;
      const msg = micErrorText(e);
      setErr(msg);
      setPhase("idle");
      // 紧凑形态不显示行内错误，必须弹出来，否则用户只看到「按了没反应」
      Toast.show({ content: msg, duration: 5000 });
    }
  }

  async function finish() {
    const rec = recorder.current;
    if (!rec) return;
    stopTick();
    const { peakRms, deviceLabel } = rec.stats();
    const blob = rec.stop();
    recorder.current = null;
    setLevel(0);
    if (peakRms < 0.002) {
      setPhase("idle");
      const dev = deviceLabel ? `（当前麦：${deviceLabel}）` : "";
      Toast.show({
        content: `几乎没收到声音${dev}：请点浏览器地址栏左侧图标检查麦克风是否选错或被静音`,
        duration: 5000,
      });
      return;
    }
    setPhase("transcribing");
    try {
      const r = mode === "elder" && personId
        ? await api.elderTranscribe(personId, blob)
        : await api.voiceTranscribe(blob);
      if (r.ok && (r.text ?? "").trim()) {
        setText(r.text ?? "");
        setMeta({
          confidence: r.confidence ?? null,
          low_confidence: r.low_confidence ?? false,
          confidence_available: r.confidence_available ?? true,
          corrections: r.corrections ?? [],
          hotwords: r.hotwords ?? [],
        });
        setLlmAvailable(Boolean(r.llm_available));
        setLlmSuggestion(r.llm_suggestion ?? "");
        setLlmReason(r.llm_reason ?? "");
        setLlmModel(r.llm_model ?? "");
        setPhase("review");
      } else {
        setPhase("idle");
        Toast.show({ content: r.note ?? r.error ?? "没听清，请再说一次，或直接打字" });
      }
    } catch (e) {
      setPhase("idle");
      if (isApiError(e) && e.status === 403) {
        setMode("relay");
        setElderOk(false);
        setGateNote(errText(e));
        Toast.show({ content: "老人语音未获授权：已切换为护理员代述（只存文本）" });
      } else {
        setErr(errText(e));
      }
    }
  }
  finishRef.current = () => void finish();

  function clearReview() {
    setText("");
    setLlmSuggestion("");
    setLlmReason("");
    setLlmModel("");
    setPolishing(false);
    setPhase("idle");
  }

  async function requestPolish() {
    const src = text.trim();
    if (!src || polishing) return;
    setPolishing(true);
    try {
      const res = await api.voicePolish(src, meta.hotwords);
      if (res.ok && res.changed && res.suggested) {
        setLlmSuggestion(res.suggested);
        setLlmReason(res.reason ?? "");
        setLlmModel(res.model ?? "");
      } else if (res.ok) {
        setLlmSuggestion("");
        Toast.show({ content: "这段话已经通顺，无需修改" });
      } else {
        Toast.show({ content: res.error ?? "暂时无法顺句，请手动修改" });
      }
    } catch (e) {
      Toast.show({ content: errText(e) });
    } finally {
      setPolishing(false);
    }
  }

  function down(e: React.PointerEvent<HTMLButtonElement>) {
    e.currentTarget.setPointerCapture(e.pointerId);
    holding.current = true;
    startY.current = e.clientY;
    cancelSwipeRef.current = false;
    setCancelSwipe(false);
    void start();
  }
  function move(e: React.PointerEvent<HTMLButtonElement>) {
    if (!holding.current || phase !== "recording") return;
    const shouldCancel = startY.current - e.clientY > 56;
    if (shouldCancel !== cancelSwipeRef.current) {
      cancelSwipeRef.current = shouldCancel;
      setCancelSwipe(shouldCancel);
    }
  }
  function up() {
    if (!holding.current) return;
    holding.current = false;
    if (phase === "recording") {
      if (cancelSwipeRef.current) {
        stopTick();
        recorder.current?.cancel();
        recorder.current = null;
        setLevel(0);
        setCancelSwipe(false);
        cancelSwipeRef.current = false;
        setPhase("idle");
        Toast.show({ content: "已取消本次录音", duration: 1500 });
      } else {
        void finish();
      }
    }
  }

  const waveHeights = [0.45, 0.85, 1.15, 0.8, 0.5].map((k) => {
    const amp = Math.min(1, Math.max(0.14, level * 14 * k));
    return Math.round(5 + amp * 16);
  });

  return (
    <>
      {err && !compact && <p className="m2-err" role="alert" style={{ textAlign: "center" }}>{err}</p>}
      {compact && phase === "recording" && (
        <div className={`m2-rec-pill${cancelSwipe ? " cancel" : ""}`} role="status" aria-live="polite">
          <span className="m2-wave-bars" aria-hidden="true">
            {waveHeights.map((h, i) => <span key={i} style={{ height: h }} />)}
          </span>
          <span>{cancelSwipe ? "松手取消录音" : `正在听 ${seconds}s · 上滑取消`}</span>
        </div>
      )}
      <button type="button" className={"m2-mic" + (compact ? " m2-mic-sm" : "")} disabled={disabled || phase === "transcribing"}
              data-on={phase === "recording"} data-rec={phase === "recording"} data-cancel={cancelSwipe} data-busy={phase === "transcribing"}
              onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onContextMenu={(e) => e.preventDefault()}
              aria-label="按住说话">
        {phase === "recording" ? (
          <>
            <span className="m2-wave-bars" aria-hidden="true">
              {waveHeights.map((h, i) => <span key={i} style={{ height: compact ? Math.max(4, Math.round(h * 0.72)) : h }} />)}
            </span>
            {!compact && <span>{cancelSwipe ? "松手取消" : `${seconds}/${MAX_RECORD_SECONDS} 秒`}</span>}
            {!compact && <span style={{ fontSize: 12.5, fontWeight: 500, opacity: 0.9 }}>{cancelSwipe ? "已上滑取消" : "松手识别 · 上滑取消"}</span>}
          </>
        ) : phase === "transcribing" ? (
          <span style={{ fontSize: compact ? 11 : 14 }}>{compact ? "…" : "识别中…"}</span>
        ) : (
          <>
            <IconMic size={compact ? 22 : 40} />
            {!compact && <span>按住说话</span>}
          </>
        )}
      </button>
      {!compact && (
      <div className="m2-tags" style={{ justifyContent: "center" }}>
        <button className="m2-tag" data-on={mode === "elder"} disabled={!elderOk}
                onClick={() => { if (elderOk) setMode("elder"); }}>老人原话</button>
        <button className="m2-tag" data-on={mode === "relay"} onClick={() => setMode("relay")}>护理员代述</button>
      </div>
      )}
      {!compact && (
      <div className="m2-mic-tip" data-rec={phase === "recording"}>
        {phase === "recording"
          ? (level > 0.01 ? "正在听…" : "再靠近一点说")
          : phase === "transcribing" ? "录音不出这台机器"
          : mode === "elder" ? "老人说了什么？按住大声说" : "替老人转述时按住说"}
      </div>
      )}
      {gateNote && !compact && (
        <div className="m2-note" style={{ textAlign: "center" }}>{gateNote}（代述只存文本，不录老人语音）</div>
      )}

      <Popup className="m2-popup" visible={phase === "review"} position="bottom" closeOnMaskClick={false}
             bodyStyle={{ borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: "18px 16px 24px", maxHeight: "82vh", overflowY: "auto" }}>
        <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 4 }}>
          核对转写 <span className="m2-tag" style={{ padding: "2px 10px", fontSize: 12 }}>{mode === "elder" ? "老人原话" : "护理员代述"}</span>
        </div>
        {meta.low_confidence && (
          <p className="m2-alert-card warn" style={{ margin: "8px 0", padding: "10px 12px" }}>
            没听清（置信度低）：请核对或重录，系统不据此硬猜。
          </p>
        )}
        {meta.confidence_available === false && (
          <p className="m2-sub" style={{ margin: "6px 0" }}>这个引擎不提供置信度：请逐字人工核对。</p>
        )}
        {(meta.corrections?.length ?? 0) > 0 && (
          <p className="m2-sub" style={{ margin: "6px 0" }}>
            已按护理词表纠正：
            {(meta.corrections ?? [])
              .map((c) => (c.to ? `${c.from}→${c.to}` : `删掉「${c.from}」`))
              .join("、")}
            （不对可以直接改字）
          </p>
        )}
        {llmSuggestion && llmSuggestion !== text.trim() && (
          <div className="m2-ai-polish">
            <div className="m2-ai-polish-head">
              <span className="m2-ai-polish-title">
                <IconSpark size={15} />
                AI 方言顺句建议{llmReason ? `（${llmReason}）` : ""}
              </span>
              <button type="button" className="m2-tag" data-on="true"
                      style={{ padding: "4px 11px", fontSize: 12, flex: "none" }}
                      onClick={() => { setText(llmSuggestion); setLlmSuggestion(""); }}>
                采用建议
              </button>
            </div>
            <div className="m2-ai-polish-text">{llmSuggestion}</div>
            {llmModel && (
              <div className="m2-ai-polish-meta">
                仅按同音方言还原，高危词硬保护；须你点确认才生效（{llmModel}）
              </div>
            )}
          </div>
        )}
        <div className="m2-review-head">
          <label className="m2-label" htmlFor="mic-review" style={{ margin: 0 }}>老人原话（改到对为止）</label>
          {llmAvailable && (
            <button type="button" className="m2-tag" disabled={polishing || !text.trim()}
                    style={{ padding: "4px 11px", fontSize: 12, flex: "none" }}
                    onClick={() => void requestPolish()}>
              {polishing ? "顺句中…" : "AI 方言顺句"}
            </button>
          )}
        </div>
        <textarea id="mic-review" className="m2-input" rows={3} maxLength={1000} value={text}
                  style={{ marginTop: 6 }}
                  onChange={(e) => setText(e.target.value)} />
        <div className="m2-sheet-actions">
          <button className="m2-secondary-btn" onClick={() => { clearReview(); void start(); }}>重录</button>
          <button className="m2-primary-btn" disabled={!text.trim()}
                  onClick={() => {
                    onAdopt(text.trim(), meta);
                    clearReview();
                  }}>确认用这段</button>
        </div>
        <button className="m2-secondary-btn" style={{ width: "100%", marginTop: 10 }}
                onClick={() => clearReview()}>不要了</button>
      </Popup>
    </>
  );
}