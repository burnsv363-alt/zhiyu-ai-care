"use client";

import { useCallback, useEffect, useState } from "react";
import { api, errText, type FamilyVoice, type VoiceStatus } from "../../lib/api";
import { setTtsEngineReady, speakForPerson, stopAllSpeech } from "../../lib/tts";
import { ConfirmDialog, StatusBadge } from "../ui";

const RELATION_PRESET = ["女儿", "儿子", "孙女", "孙子", "老伴"] as const;

/** 亲情音色管理（Audio8-TTS-Realistic-Air 0.6B 本地零样本克隆）：
 *  需家属明确授权方可登记；支持试听与随时撤回（撤回后物理销毁样本与缓存）。 */
export default function FamilyVoicePanel({ personId }: { personId: string }) {
  const [voices, setVoices] = useState<FamilyVoice[]>([]);
  const [status, setStatus] = useState<VoiceStatus | null>(null);
  const [relation, setRelation] = useState("女儿");
  const [speakerName, setSpeakerName] = useState("");
  const [refText, setRefText] = useState("");
  const [consentedBy, setConsentedBy] = useState("");
  const [note, setNote] = useState("");
  const [consentChecked, setConsentChecked] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [playingId, setPlayingId] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [confirmWithdraw, setConfirmWithdraw] = useState<FamilyVoice | null>(null);

  const load = useCallback(async () => {
    try {
      const [listRes, stRes] = await Promise.all([
        api.familyVoices(personId),
        api.voiceStatus().catch(() => null),
      ]);
      setVoices(listRes.voices);
      setStatus(stRes);
      if (stRes) setTtsEngineReady(Boolean(stRes.tts_available));
    } catch (e) {
      setErr(errText(e));
    }
  }, [personId]);

  useEffect(() => {
    void load();
    return () => { stopAllSpeech(); };
  }, [load]);

  async function submit() {
    setErr("");
    setMsg("");
    if (!relation.trim()) { setErr("请填写家属关系称呼（如：女儿）"); return; }
    if (refText.trim().length < 4) { setErr("请准确填写参考录音里说的话（至少 4 个字）"); return; }
    if (!consentedBy.trim()) { setErr("请填写授权人姓名"); return; }
    if (!consentChecked) { setErr("必须勾选确认已获得家属本人明确授权"); return; }
    if (!file) { setErr("请选择 5–15 秒的清晰 WAV 录音文件"); return; }

    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("relation_label", relation.trim());
      fd.append("speaker_name", speakerName.trim());
      fd.append("ref_text", refText.trim());
      fd.append("consented_by", consentedBy.trim());
      fd.append("consent_confirmed", "true");
      fd.append("note", note.trim());
      fd.append("audio", file, file.name || "family_ref.wav");
      await api.uploadFamilyVoice(personId, fd);
      setSpeakerName("");
      setRefText("");
      setNote("");
      setConsentChecked(false);
      setFile(null);
      setMsg("亲情音色已登记（样本仅存院内本机，操作已留痕）");
      await load();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function withdraw(voiceId: string) {
    setBusy(true);
    setErr("");
    setMsg("");
    try {
      await api.withdrawFamilyVoice(personId, voiceId);
      setMsg("已撤回授权，参考音频与合成缓存已物理销毁");
      await load();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function preview(v: FamilyVoice) {
    if (playingId === v.id) {
      stopAllSpeech();
      setPlayingId(null);
      return;
    }
    setErr("");
    setMsg("");
    setPlayingId(v.id);
    const mode = await speakForPerson(
      personId,
      "您好，天凉了记得多喝口温水，慢慢歇一会儿，不着急。",
      {
        voiceId: v.id,
        forceTryFamily: true,
        onEnd: () => setPlayingId(null),
      },
    );
    if (mode !== "family") {
      setMsg("本地 Audio8-TTS 未就绪，已自动回退系统语音试听");
    }
  }

  return (
    <fieldset className="adm-group">
      <legend className="adm-group-title">亲情音色陪伴（Audio8-TTS 0.6B 本地零样本克隆）</legend>
      <p className="adm-group-hint">
        上传子女/孙辈 5–15 秒清晰 WAV 录音与对应文字，经家属明确授权后，护理员安抚播报时可优先使用亲情音色。
        样本仅存院内、严禁虚假承诺与医疗指令，可随时一键撤回销毁。
      </p>

      <div className="row mb-3" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        {status?.tts_available ? (
          <StatusBadge tone="ok">本机克隆引擎就绪 · {status.tts_model || "Audio8-TTS"}</StatusBadge>
        ) : (
          <StatusBadge tone="warn">
            本地克隆引擎未开启（登记正常保存，播报自动退回浏览器朗读）
          </StatusBadge>
        )}
        {status?.tts_reason && !status.tts_available && (
          <span className="muted text-xs">{status.tts_reason}</span>
        )}
      </div>

      {voices.length === 0 ? (
        <p className="muted text-sm mt-0 mb-3">这位老人还没有登记亲情音色。</p>
      ) : (
        <div className="table-wrap mb-3">
          <table className="table">
            <thead>
              <tr>
                <th>关系称呼</th>
                <th>录制人</th>
                <th>授权状态</th>
                <th>授权人 / 时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {voices.map((v) => (
                <tr key={v.id}>
                  <td>{v.relation_label}</td>
                  <td>{v.speaker_name || "—"}</td>
                  <td>
                    {v.consent_status === "given" ? (
                      <StatusBadge tone="ok">已授权</StatusBadge>
                    ) : (
                      <StatusBadge tone="muted">已撤回并销毁</StatusBadge>
                    )}
                  </td>
                  <td className="muted">
                    {v.consented_by} · {v.consented_at.slice(0, 10)}
                  </td>
                  <td>
                    <div className="row" style={{ gap: 6 }}>
                      {v.consent_status === "given" && (
                        <>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            disabled={busy}
                            onClick={() => void preview(v)}
                          >
                            {playingId === v.id ? "停止" : "试听"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            disabled={busy}
                            onClick={() => setConfirmWithdraw(v)}
                          >
                            撤回并销毁
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="form-grid">
        <div>
          <div className="adm-field-label">关系称呼 *</div>
          <div className="row mb-2" style={{ gap: 6, flexWrap: "wrap" }}>
            {RELATION_PRESET.map((r) => (
              <button
                key={r}
                type="button"
                className="btn btn-ghost"
                data-on={relation === r}
                aria-pressed={relation === r}
                style={{ minHeight: 30, padding: "2px 10px", fontSize: 13 }}
                onClick={() => setRelation(r)}
              >
                {r}
              </button>
            ))}
          </div>
          <input
            className="input"
            placeholder="也可自定义（如：大女儿）"
            value={relation}
            onChange={(e) => setRelation(e.target.value)}
          />
        </div>

        <div>
          <div className="adm-field-label">录制人姓名（可空）</div>
          <input
            className="input"
            placeholder="如：王小红"
            value={speakerName}
            onChange={(e) => setSpeakerName(e.target.value)}
          />
        </div>

        <div>
          <div className="adm-field-label">授权确认人 *</div>
          <input
            className="input"
            placeholder="签署/口头授权的家属姓名"
            value={consentedBy}
            onChange={(e) => setConsentedBy(e.target.value)}
          />
        </div>

        <div>
          <div className="adm-field-label">参考录音（WAV，5–15 秒，≤ 4 MB）*</div>
          <input
            className="input"
            type="file"
            accept=".wav,audio/wav"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </div>

        <div style={{ gridColumn: "1 / -1" }}>
          <div className="adm-field-label">参考录音逐字稿（Audio8 零样本克隆必填，须与录音内容一致）*</div>
          <input
            className="input"
            placeholder="例：妈，天冷了记得多喝点温水，我在外头挺好的，您安心吃饭歇着。"
            value={refText}
            onChange={(e) => setRefText(e.target.value)}
          />
        </div>

        <div style={{ gridColumn: "1 / -1" }}>
          <div className="adm-field-label">备注（可空）</div>
          <input
            className="input"
            placeholder="如：2026-12-11 家属探视时现场录制"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </div>

        <div style={{ gridColumn: "1 / -1" }}>
          <label className="check-row">
            <input
              type="checkbox"
              checked={consentChecked}
              onChange={(e) => setConsentChecked(e.target.checked)}
            />
            已取得家属本人明确授权：仅用于院内安抚与生活提醒播报，不作医疗指令或虚假承诺，可随时撤回并物理销毁样本
          </label>
        </div>
      </div>

      <div className="row mt-2">
        <button type="button" className="btn btn-main btn-sm" disabled={busy} onClick={() => void submit()}>
          {busy ? "登记中…" : "登记亲情音色"}
        </button>
      </div>

      {msg && <p className="muted text-sm mt-2">{msg}</p>}
      {err && <p className="err-line mt-2" role="alert">{err}</p>}

      <ConfirmDialog
        open={confirmWithdraw !== null}
        title={`确认撤回「${confirmWithdraw?.relation_label ?? ""}」的亲情音色授权？`}
        body="撤回后将立刻物理删除服务器上的参考音频文件与对应合成缓存，并写入审计留痕。"
        confirmLabel="确认撤回并销毁"
        danger
        busy={busy}
        onCancel={() => setConfirmWithdraw(null)}
        onConfirm={() => {
          if (!confirmWithdraw) return;
          const id = confirmWithdraw.id;
          setConfirmWithdraw(null);
          void withdraw(id);
        }}
      />
    </fieldset>
  );
}
