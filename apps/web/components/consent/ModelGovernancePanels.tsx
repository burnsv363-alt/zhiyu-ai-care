"use client";

import { useState } from "react";
import {
  api,
  type EthicsReview,
  type ModelCall,
  type ModelStatus,
  type Notice,
} from "../../lib/api";
import { modelStatusLabel } from "../../lib/auditLabels";
import { IconScroll, IconShield } from "../Icon";
import { StatusBadge } from "../ui";

const CONCLUSION_LABEL: Record<EthicsReview["conclusion"], string> = {
  approved: "已通过",
  rejected: "未通过",
  pending: "审查中",
};

/** 机构级模型治理面板：云端模型总开关 + 知情告知版本 + 伦理/专业审查记录。 */
export function ModelGovernanceTop({
  status,
  recipient,
  notices,
  ethics,
  busy,
  onRun,
}: {
  status: ModelStatus | null;
  recipient: string;
  notices: Notice[];
  ethics: EthicsReview[];
  busy: boolean;
  onRun: (fn: () => Promise<unknown>, okMsg: string) => Promise<void>;
}) {
  const [noticeVersion, setNoticeVersion] = useState("");
  const [noticeText, setNoticeText] = useState("");
  const [eScope, setEScope] = useState("老人语音录音+案例库");
  const [eOrg, setEOrg] = useState("");
  const [eConclusion, setEConclusion] = useState<EthicsReview["conclusion"]>("pending");
  const [eDoc, setEDoc] = useState("");
  const [eDate, setEDate] = useState("");
  const [eSimulated, setESimulated] = useState(false);
  const [eNote, setENote] = useState("");

  return (
    <>
      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="card-title">
            <span className="icon-badge ib-sky"><IconShield /></span>
            <div className="k">云端模型总开关</div>
          </div>
          <StatusBadge tone={status?.available ? "ok" : "muted"}>
            {status?.available ? "可用" : "未开启"}
          </StatusBadge>
        </div>
        <p className="muted mt-0">
          当前状态：<strong>{status?.status ?? "…"}</strong> · 接收方：{recipient || "…"}
        </p>
        <p className="muted text-xs">
          口径统一：录音只在本机识别、音频不出院；转写经人工核对后，仅脱敏文本在「按人授权 + 总开关 + 部署审批」齐备时出院给上述接收方。
        </p>
        {status?.consent_note && <p className="muted">{status.consent_note}</p>}
        <div className="row">
          <button
            type="button"
            className="btn btn-main btn-sm"
            disabled={busy}
            onClick={() => void onRun(() => api.modelSwitch(true), "总开关已打开（仍须按人授权+部署审批才生效）")}
          >
            打开总开关
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            disabled={busy}
            onClick={() => void onRun(() => api.modelSwitch(false), "总开关已关闭，所有模型调用停止")}
          >
            关闭总开关
          </button>
        </div>
      </div>

      <div className="card" data-zone="admin">
        <div className="card-title mb-2">
          <span className="icon-badge ib-sky"><IconScroll /></span>
          <div className="k m-0">知情告知版本</div>
        </div>
        <div className="form-grid">
          <input className="input" placeholder="版本号（如 v2）" value={noticeVersion} onChange={(e) => setNoticeVersion(e.target.value)} />
          <input className="input" placeholder="告知正文（发送范围/脱敏/可撤回）" value={noticeText} onChange={(e) => setNoticeText(e.target.value)} />
          <button
            type="button"
            className="btn btn-main"
            disabled={busy || !noticeVersion.trim() || !noticeText.trim()}
            onClick={() => void onRun(async () => {
              await api.createNotice({ version: noticeVersion, text: noticeText });
              setNoticeVersion("");
              setNoticeText("");
            }, "告知版本已登记")}
          >
            登记新版本
          </button>
        </div>
        {notices.map((n) => (
          <div className="tip-row" key={n.id}>
            <p className="m-0"><span className="chip">{n.version}</span> {n.text}</p>
            <p className="muted mt-1 mb-0 text-xs">{n.recipient} · {n.created_by} · {n.created_at.slice(0, 16).replace("T", " ")}</p>
          </div>
        ))}
      </div>

      <div className="card" data-zone="admin">
        <div className="card-title mb-2">
          <span className="icon-badge ib-amber"><IconShield /></span>
          <div className="k m-0">伦理 / 专业审查记录（机构级硬闸）</div>
        </div>
        <p className="muted mt-0">无「已通过」记录时，老人录音一律拒录。通过的审查须有文号与日期。</p>
        <div className="form-grid">
          <input className="input" placeholder="审查范围" value={eScope} onChange={(e) => setEScope(e.target.value)} />
          <input className="input" placeholder="审查机构" value={eOrg} onChange={(e) => setEOrg(e.target.value)} />
          <select className="input" value={eConclusion} aria-label="审查结论" onChange={(e) => setEConclusion(e.target.value as EthicsReview["conclusion"])}>
            <option value="pending">审查中</option>
            <option value="approved">已通过</option>
            <option value="rejected">未通过</option>
          </select>
          <input className="input" placeholder="文号（通过必填）" value={eDoc} onChange={(e) => setEDoc(e.target.value)} />
          <input className="input" placeholder="审查日期（通过必填，如 2026-11-23）" value={eDate} onChange={(e) => setEDate(e.target.value)} />
          <input className="input" placeholder="备注（可选）" value={eNote} onChange={(e) => setENote(e.target.value)} />
          {status?.simulated_allowed && (
            <label className="check-row">
              <input type="checkbox" checked={eSimulated} onChange={(e) => setESimulated(e.target.checked)} />
              虚构演示记录（仅测试/临时库；正式库拒收）
            </label>
          )}
          <button
            type="button"
            className="btn btn-main"
            disabled={busy || !eScope.trim() || !eOrg.trim() || (eConclusion === "approved" && (!eDoc.trim() || !eDate.trim()))}
            onClick={() => void onRun(async () => {
              await api.createEthics({
                scope: eScope,
                organization: eOrg,
                conclusion: eConclusion,
                doc_no: eDoc || undefined,
                reviewed_at: eDate || undefined,
                simulated: eSimulated,
                note: eNote || undefined,
              });
              setEOrg("");
              setEDoc("");
              setEDate("");
              setENote("");
              setESimulated(false);
            }, "伦理审查记录已登记")}
          >
            登记审查记录
          </button>
        </div>
        {ethics.length === 0 && <p className="muted mb-0 mt-2">还没有审查记录。</p>}
        {ethics.map((e) => (
          <div className="tip-row" key={e.id}>
            <p className="m-0">
              <StatusBadge tone={e.conclusion === "approved" ? "ok" : "warn"}>
                {CONCLUSION_LABEL[e.conclusion]}
              </StatusBadge>{" "}
              {e.organization} · {e.scope}
              {e.simulated === 1 && <span className="chip ml-1" data-status="paused">虚构演示</span>}
            </p>
            <p className="muted mt-1 mb-0 text-xs">
              {e.doc_no ? `文号 ${e.doc_no} · ` : ""}{e.reviewed_at ?? ""} · {e.recorded_by} 登记于 {e.recorded_at.slice(0, 16).replace("T", " ")}
              {e.note ? ` · ${e.note}` : ""}
            </p>
          </div>
        ))}
      </div>
    </>
  );
}

/** 云端模型调用审计表（不存原文）。 */
export function ModelCallsCard({
  calls,
  onRefresh,
}: {
  calls: ModelCall[];
  onRefresh: () => void;
}) {
  return (
    <div className="card" data-zone="admin">
      <div className="card-head">
        <div className="card-title">
          <span className="icon-badge ib-sky"><IconScroll /></span>
          <div className="k">模型调用审计（不存原文）</div>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onRefresh}>刷新</button>
      </div>
      {calls.length === 0 && <p className="muted mb-0">还没有模型调用记录。</p>}
      {calls.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>时间</th><th>老人</th><th>结果</th><th>耗时</th><th>接收方</th></tr></thead>
            <tbody>
              {calls.map((c) => (
                <tr key={c.id}>
                  <td className="muted">{c.created_at.slice(0, 19).replace("T", " ")}</td>
                  <td className="muted">{c.person_id}</td>
                  <td>
                    <StatusBadge tone={c.status === "used" ? "ok" : "warn"}>
                      {modelStatusLabel(c.status)}
                    </StatusBadge>
                  </td>
                  <td className="muted">{c.latency_ms != null ? `${c.latency_ms}ms` : "—"}</td>
                  <td className="muted">{c.origin ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
