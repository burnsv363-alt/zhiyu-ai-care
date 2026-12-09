"use client";

import { useCallback, useEffect, useState } from "react";
import {
  api, errText,
  type CaseExport, type ConsentKind, type ConsentOverviewRow, type ConsentView, type EthicsReview,
  type ModelCall, type ModelStatus, type Notice, type Person,
} from "../lib/api";
import { IconLock, IconShield } from "./Icon";
import { ConfirmDialog, ElderAvatar, StatusBadge } from "./ui";
import { ModelCallsCard, ModelGovernanceTop } from "./consent/ModelGovernancePanels";

const KIND_LABEL: Record<ConsentKind, string> = {
  text: "云端文本",
  voice: "老人录音",
  case: "案例出院",
};

function KindBadge({ status }: { status: string }) {
  if (status === "given") return <StatusBadge tone="ok">已授权</StatusBadge>;
  if (status === "withdrawn") return <StatusBadge tone="muted">已撤回</StatusBadge>;
  return <StatusBadge tone="warn">未授权</StatusBadge>;
}

export default function ConsentAdmin({ persons }: { persons: Person[] }) {
  const [personId, setPersonId] = useState("");
  const [kind, setKind] = useState<ConsentKind>("text");
  const [consent, setConsent] = useState<ConsentView | null>(null);
  const [notices, setNotices] = useState<Notice[]>([]);
  const [recipient, setRecipient] = useState("");
  const [status, setStatus] = useState<ModelStatus | null>(null);
  const [calls, setCalls] = useState<ModelCall[]>([]);
  const [ethics, setEthics] = useState<EthicsReview[]>([]);
  const [overview, setOverview] = useState<ConsentOverviewRow[]>([]);
  const [overviewNote, setOverviewNote] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const [grantNotice, setGrantNotice] = useState("");
  const [consentNote, setConsentNote] = useState("");
  const [grantEthics, setGrantEthics] = useState("");
  const [proxySigned, setProxySigned] = useState(false);
  const [gName, setGName] = useState("");
  const [gRelation, setGRelation] = useState("");
  const [gSignedAt, setGSignedAt] = useState("");
  const [exported, setExported] = useState<CaseExport | null>(null);
  const [revokeOpen, setRevokeOpen] = useState(false);

  const reload = useCallback(async () => {
    const [n, s, c, e, o] = await Promise.all([
      api.notices(), api.modelStatus(), api.modelCalls(), api.ethicsReviews(), api.consentOverview(),
    ]);
    setNotices(n.notices);
    setRecipient(n.recipient);
    setStatus(s);
    setCalls(c.calls);
    setEthics(e.reviews);
    setOverview(o.overview);
    setOverviewNote(o.note);
    if (personId) setConsent(await api.consent(personId, kind));
  }, [personId, kind]);

  useEffect(() => {
    reload().catch((e) => setErr(errText(e)));
  }, [reload]);

  async function run(fn: () => Promise<unknown>, okMsg: string) {
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      await fn();
      setMsg(okMsg);
      await reload();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function doExport() {
    setErr("");
    setExported(null);
    try {
      setExported(await api.caseExport(personId));
    } catch (e) {
      setErr(errText(e));
    }
  }

  const approvedEthics = ethics.filter((e) => e.conclusion === "approved");
  const proxyIncomplete = proxySigned && (!gName.trim() || !gRelation.trim() || !gSignedAt.trim());
  const grantDisabled = busy || !grantNotice || (kind === "voice" && !grantEthics) || proxyIncomplete;
  const currentPerson = persons.find((p) => p.id === personId);

  return (
    <section className="rise rise-2">
      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="card-title">
            <span className="icon-badge ib-sky"><IconShield /></span>
            <div className="k">授权总览（未授权老人禁止调用大模型）</div>
          </div>
          <span className="chip">{overview.length} 位</span>
        </div>
        <p className="muted text-xs mt-0 mb-2">{overviewNote}</p>
        <p className="muted text-xs mt-0 mb-2">
          三列含义：云端文本 = 脱敏观察/记录可否进大模型；老人录音 = 可否录老人声音（另需伦理审查）；案例出院 = 表达式+类别可否对外分享。
        </p>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>老人</th><th>云端文本</th><th>老人录音</th><th>案例出院</th><th>告知版本</th></tr></thead>
            <tbody>
              {overview.map((o) => (
                <tr
                  key={o.person_id}
                  className="clickable"
                  onClick={() => { setPersonId(o.person_id); setKind("text"); setExported(null); }}
                >
                  <td>
                    <span className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
                      <ElderAvatar name={o.preferred_name || o.name} seed={o.person_id} size={26} />
                      <span>{o.preferred_name || o.name}{o.bed_no ? `（${o.bed_no} 床）` : ""}</span>
                    </span>
                  </td>
                  <td><KindBadge status={o.kinds.text} /></td>
                  <td><KindBadge status={o.kinds.voice} />{o.proxy_signed === 1 && <span className="muted"> · 代签</span>}</td>
                  <td><KindBadge status={o.kinds.case} /></td>
                  <td className="muted">{o.notice_version ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted text-xs mt-2 mb-0">点击任意一行即可跳转到下方逐人登记区。</p>
      </div>

      <ModelGovernanceTop status={status} recipient={recipient} notices={notices} ethics={ethics} busy={busy} onRun={run} />

      <div className="card" data-zone="review">
        <div className="card-title mb-2">
          <span className="icon-badge ib-amber"><IconLock /></span>
          <div className="k m-0">按人授权登记（硬闸 · 分类型）</div>
        </div>
        <select
          className="input w-md"
          value={personId}
          aria-label="选择老人进行授权登记"
          onChange={(e) => { setPersonId(e.target.value); setExported(null); }}
        >
          <option value="">选择老人</option>
          {persons.map((p) => (
            <option key={p.id} value={p.id}>{p.preferred_name || p.name}{p.bed_no ? `（${p.bed_no} 床）` : ""}</option>
          ))}
        </select>
        {personId && (
          <div className="row mt-3" role="group" aria-label="授权类型">
            {(Object.keys(KIND_LABEL) as ConsentKind[]).map((k) => (
              <button
                key={k}
                type="button"
                className="btn btn-ghost btn-sm"
                data-on={kind === k}
                aria-pressed={kind === k}
                onClick={() => { setKind(k); setExported(null); }}
              >
                {KIND_LABEL[k]}
                {consent?.kinds ? ` · ${consent.kinds[k] === "given" ? "已授权" : consent.kinds[k] === "withdrawn" ? "已撤回" : "未授权"}` : ""}
              </button>
            ))}
          </div>
        )}
        {personId && consent && (
          <>
            <p className="mt-3">
              「{KIND_LABEL[kind]}」当前：<KindBadge status={consent.current.status} />
              {"notice_version" in consent.current && consent.current.notice_version &&
                <span className="muted"> · 告知 {consent.current.notice_version}</span>}
              {"recorded_by" in consent.current && consent.current.recorded_by &&
                <span className="muted"> · {consent.current.recorded_by} 登记</span>}
              {"proxy_signed" in consent.current && consent.current.proxy_signed === 1 &&
                <span className="muted"> · 监护人代签（{consent.current.guardian_name} · {consent.current.guardian_relation}）</span>}
            </p>
            {kind === "voice" && consent.voice_gate && !consent.voice_gate.allowed && (
              <p className="callout-warn">录音闸未放行：{consent.voice_gate.reasons.join("；")}</p>
            )}
            <div className="form-grid">
              <select className="input" value={grantNotice} aria-label="绑定告知版本" onChange={(e) => setGrantNotice(e.target.value)}>
                <option value="">绑定告知版本（授权必填）</option>
                {notices.map((n) => <option key={n.id} value={n.id}>{n.version}</option>)}
              </select>
              {kind === "voice" && (
                <select className="input" value={grantEthics} aria-label="绑定伦理审查" onChange={(e) => setGrantEthics(e.target.value)}>
                  <option value="">绑定已通过的伦理审查（录音授权必填）</option>
                  {approvedEthics.map((e) => (
                    <option key={e.id} value={e.id}>{e.organization} · {e.doc_no ?? e.id}{e.simulated === 1 ? "［虚构演示］" : ""}</option>
                  ))}
                </select>
              )}
              <input className="input" placeholder="备注（如：监护人当面同意）" value={consentNote} onChange={(e) => setConsentNote(e.target.value)} />
              <label className="check-row">
                <input type="checkbox" checked={proxySigned} onChange={(e) => setProxySigned(e.target.checked)} />
                监护人代签（本人无法签署时）
              </label>
              {proxySigned && (
                <>
                  <input className="input" placeholder="监护人姓名（必填）" value={gName} onChange={(e) => setGName(e.target.value)} />
                  <input className="input" placeholder="与老人关系（必填，如子女）" value={gRelation} onChange={(e) => setGRelation(e.target.value)} />
                  <input className="input" placeholder="签署时间（必填，如 2026-11-23T10:00）" value={gSignedAt} onChange={(e) => setGSignedAt(e.target.value)} />
                </>
              )}
              <button
                type="button"
                className="btn btn-main"
                disabled={grantDisabled}
                onClick={() => void run(async () => {
                  await api.setConsent(personId, {
                    status: "given",
                    kind,
                    notice_version_id: grantNotice,
                    note: consentNote || undefined,
                    ethics_review_id: kind === "voice" ? grantEthics : undefined,
                    proxy_signed: proxySigned || undefined,
                    guardian_name: proxySigned ? gName : undefined,
                    guardian_relation: proxySigned ? gRelation : undefined,
                    guardian_signed_at: proxySigned ? gSignedAt : undefined,
                  });
                  setConsentNote("");
                }, `已登记「${KIND_LABEL[kind]}」授权`)}
              >
                登记授权
              </button>
              <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => setRevokeOpen(true)}>
                撤回授权
              </button>
              {kind === "case" && (
                <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void doExport()}>
                  案例出院（仅表达式+类别）
                </button>
              )}
            </div>
            {exported && (
              <div className="surface-box mt-2">
                <div className="k mb-2">出院内容（{exported.items.length} 条已确认案例）</div>
                {exported.items.length === 0 && <p className="muted m-0">没有已确认案例可出院。</p>}
                {exported.items.map((it, i) => (
                  <p key={i} className="mt-1 mb-0"><span className="chip">{it.category}</span> {it.expression}</p>
                ))}
                <p className="muted text-xs mt-2 mb-0">{exported.note}</p>
              </div>
            )}
            {consent.history.length > 0 && (
              <details className="mt-2">
                <summary className="muted">授权历史（{consent.history.length}）</summary>
                {consent.history.map((h) => (
                  <p key={h.id} className="muted mt-1 mb-0 text-xs">
                    {h.recorded_at.slice(0, 16).replace("T", " ")} · {h.recorded_by} ·
                    {h.status === "given" ? " 授权" : " 撤回"}{h.notice_version ? `（告知 ${h.notice_version}）` : ""}
                    {h.proxy_signed === 1 ? ` · 代签（${h.guardian_name} · ${h.guardian_relation} · ${h.guardian_signed_at}）` : ""}
                    {h.note ? ` · ${h.note}` : ""}
                  </p>
                ))}
              </details>
            )}
          </>
        )}
      </div>

      <ModelCallsCard
        calls={calls}
        onRefresh={() => void run(async () => { setCalls((await api.modelCalls()).calls); }, "已刷新")}
      />

      {err && <p className="err-line mt-2" role="alert">{err}</p>}
      {msg && <p className="ok-line mt-2" role="status">{msg}</p>}
      <ConfirmDialog
        open={revokeOpen}
        title={`确认撤回「${currentPerson?.preferred_name || currentPerson?.name || ""}」的${KIND_LABEL[kind]}授权？`}
        body="撤回后立刻生效，该老人对应的云端调用或老人录音入口会被硬闸拦截；历史留痕保持不变，后续随时可重新登记。"
        confirmLabel="确认撤回"
        danger
        busy={busy}
        onCancel={() => setRevokeOpen(false)}
        onConfirm={() => {
          setRevokeOpen(false);
          void run(
            () => api.setConsent(personId, { status: "withdrawn", kind, note: consentNote || undefined }),
            `已撤回「${KIND_LABEL[kind]}」：立即失效`,
          );
        }}
      />
    </section>
  );
}
