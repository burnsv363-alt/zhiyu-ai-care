"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, errText, type KbDocument, type Person, type QaMeta } from "../lib/api";
import { IconFolder, IconShield, IconSprout } from "./Icon";
import { ConfirmDialog, StatusBadge } from "./ui";
import { IllustAllClear } from "./ui/Illustrations";
import DocPeek, { KB_CATEGORIES, KB_STATUS_LABEL } from "./kb/DocPeek";
import PersonalKb from "./kb/PersonalKb";

type Scope = "nursing" | "system" | "personal";

const SCOPE_META: Record<Scope, { label: string; hint: string }> = {
  nursing: {
    label: "护理知识库",
    hint: "官方/权威护理信息与机构手册，断网时的底气。上传即草稿，人审确认后才参与检索。",
  },
  system: {
    label: "系统知识库",
    hint: "机构自己的制度、隐私政策、探视与收费说明。管理员问智能体时从这里给真实答案，不靠模型编。",
  },
  personal: {
    label: "个人知识库",
    hint: "每位老人的档案要点、已确认做法、已验证案例与最近记录——自动聚合，不另存一份，改了档案这里立刻同步。",
  },
};

function DocHead({ d, onPeek }: { d: KbDocument; onPeek?: (id: string) => void }) {
  const tone = d.status === "confirmed" ? "ok" : d.status === "draft" ? "warn" : "muted";
  return (
    <>
      <p className="m-0">
        <StatusBadge tone={tone}>{KB_STATUS_LABEL[d.status]}</StatusBadge>{" "}
        <span className="chip">{d.category}</span>{" "}
        <strong>{d.title}</strong>
        <span className="muted"> · {d.format} · {d.chunk_n} 块</span>
        {d.simulated === 1 && <span className="chip ml-1" data-status="paused">模拟演示</span>}
      </p>
      <p className="muted mt-1 mb-0 text-xs">
        {d.uploaded_by} 上传于 {d.uploaded_at.slice(0, 16).replace("T", " ")}
        {d.license_note ? ` · ${d.license_note}` : ""}
        {d.reviewed_by ? ` · ${d.reviewed_by} 审于 ${d.reviewed_at?.slice(0, 16).replace("T", " ")}` : ""}
      </p>
      {onPeek && (
        <div className="mt-1">
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onPeek(d.id)}>看原文 / 改属性</button>
        </div>
      )}
    </>
  );
}

/** 知识库管理：护理库 / 系统库 / 个人库三个入口，各自说清「谁能改、什么时候生效」。 */
export default function KbAdmin({ persons }: { persons: Person[] }) {
  const [scope, setScope] = useState<Scope>("nursing");
  const [docs, setDocs] = useState<KbDocument[]>([]);
  const [title, setTitle] = useState("");
  const [licenseNote, setLicenseNote] = useState("");
  const [category, setCategory] = useState<string>("日常护理");
  const [simulated, setSimulated] = useState(false);
  const [filter, setFilter] = useState("");
  const [reviewed, setReviewed] = useState<Record<string, boolean>>({});
  const [peek, setPeek] = useState("");
  const [rejectNotes, setRejectNotes] = useState<Record<string, string>>({});
  const [confirmAct, setConfirmAct] = useState<{
    title: string;
    body: string;
    confirmLabel: string;
    run: () => Promise<unknown>;
    okMsg: string;
  } | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [fileName, setFileName] = useState("");
  const [meta, setMeta] = useState<QaMeta | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const listScope = scope === "system" ? "system" : "nursing";

  const load = useCallback(() => {
    if (scope === "personal") return;
    api.kbDocuments(listScope).then((r) => setDocs(r.documents)).catch((e) => setErr(errText(e)));
  }, [scope, listScope]);

  useEffect(() => {
    load();
    api.qaMeta().then(setMeta).catch(() => setMeta(null));
  }, [load]);

  async function run(fn: () => Promise<unknown>, okMsg: string) {
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      await fn();
      setMsg(okMsg);
      load();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function upload() {
    const f = fileRef.current?.files?.[0];
    if (!f) { setErr("先选择文件（Markdown / TXT / PDF / Word）"); return; }
    const fd = new FormData();
    fd.append("file", f);
    fd.append("title", title);
    fd.append("license_note", licenseNote);
    fd.append("category", category);
    fd.append("simulated", String(simulated));
    fd.append("scope", listScope);
    await run(async () => {
      const r = await api.kbUpload(fd);
      setTitle("");
      setLicenseNote("");
      setSimulated(false);
      setFileName("");
      if (fileRef.current) fileRef.current.value = "";
      setMsg(`已上传 ${r.chunks} 块（${r.format}·${category}），草稿待人审`);
    }, "上传完成");
  }

  const shown = filter ? docs.filter((d) => d.category === filter) : docs;
  const drafts = shown.filter((d) => d.status === "draft");
  const confirmed = shown.filter((d) => d.status === "confirmed");
  const closed = shown.filter((d) => d.status === "retired" || d.status === "rejected");

  return (
    <section className="rise rise-2">
      <div className="row mb-3" role="tablist" aria-label="知识库分类">
        {(Object.keys(SCOPE_META) as Scope[]).map((s) => (
          <button
            key={s}
            type="button"
            role="tab"
            aria-selected={scope === s}
            className="btn btn-ghost btn-sm"
            data-on={scope === s}
            onClick={() => { setScope(s); setErr(""); setMsg(""); }}
          >
            {SCOPE_META[s].label}
          </button>
        ))}
      </div>
      <p className="muted mt-0">{SCOPE_META[scope].hint}</p>

      {scope === "personal" ? <PersonalKb persons={persons} /> : (
        <>
          <div className="card" data-zone="admin">
            <div className="card-title mb-2">
              <span className="icon-badge ib-sky"><IconFolder /></span>
              <div className="k m-0">上传到「{SCOPE_META[scope].label}」（解析 → 向量化 → 人审）</div>
            </div>
            <p className="muted mt-0">
              支持 Markdown / TXT / PDF / Word(docx)。上传即草稿，<strong>人审确认后才可检索</strong>。
            </p>
            <p className="callout-warn">
              内容专业审查状态：外部专业/法律审查未完成（外部待办）。库内内容须经管理员逐条人审；
              涉及用药/处置的条目以医嘱与机构流程为准，知识库不构成医疗建议。
            </p>
            <div className="form-grid">
              <div className="filepick">
                <input
                  ref={fileRef}
                  type="file"
                  accept=".md,.markdown,.txt,.pdf,.docx"
                  onChange={(e) => setFileName(e.target.files?.[0]?.name ?? "")}
                />
                <button type="button" className="btn btn-ghost" onClick={() => fileRef.current?.click()}>选择文件</button>
                <span className="filepick-name">{fileName || "未选择文件（md/txt/pdf/docx）"}</span>
              </div>
              <input className="input" placeholder="文档标题（可选，默认文件名）" value={title} onChange={(e) => setTitle(e.target.value)} />
              <select className="input" value={category} aria-label="上传分类" onChange={(e) => setCategory(e.target.value)}>
                {KB_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
              <input className="input" placeholder="来源/许可备注（如：机构自编手册 v1）" value={licenseNote} onChange={(e) => setLicenseNote(e.target.value)} />
              {meta?.simulated_allowed && (
                <label className="check-row">
                  <input type="checkbox" checked={simulated} onChange={(e) => setSimulated(e.target.checked)} />
                  模拟演示文档（仅测试/临时库；正式检索不收录）
                </label>
              )}
              <button type="button" className="btn btn-main" disabled={busy} onClick={() => void upload()}>
                上传（草稿待人审）
              </button>
            </div>
          </div>

          <div className="row my-3" role="group" aria-label="按分类过滤">
            <button type="button" className="btn btn-ghost btn-sm" data-on={filter === ""} aria-pressed={filter === ""} onClick={() => setFilter("")}>
              全部
            </button>
            {KB_CATEGORIES.map((c) => (
              <button key={c} type="button" className="btn btn-ghost btn-sm" data-on={filter === c} aria-pressed={filter === c} onClick={() => setFilter(c)}>
                {c}
              </button>
            ))}
          </div>

          <div className="card" data-zone="review">
            <div className="card-head">
              <div className="card-title">
                <span className="icon-badge ib-amber"><IconShield /></span>
                <div className="k">文档待审核（未审不检索）</div>
              </div>
              <span className="chip">{drafts.length} 份</span>
            </div>
            {drafts.length === 0 && (
              <div className="empty">
                <IllustAllClear size={74} />
                <span>没有待审核文档，新上传的文档会出现在这里等待人审。</span>
              </div>
            )}
            {drafts.map((d) => (
              <div className="tip-row" key={d.id}>
                <DocHead d={d} onPeek={setPeek} />
                <div className="row mt-2">
                  <label className="check-row">
                    <input
                      type="checkbox"
                      checked={!!reviewed[d.id]}
                      onChange={(e) => setReviewed((m) => ({ ...m, [d.id]: e.target.checked }))}
                    />
                    我已逐条审阅内容
                  </label>
                  <button
                    type="button"
                    className="btn btn-main btn-sm"
                    disabled={busy || !reviewed[d.id]}
                    onClick={() => void run(() => api.kbReview(d.id, { status: "confirmed", reviewed: true }), `「${d.title}」审核通过，已入库可检索`)}
                  >
                    通过
                  </button>
                  <input
                    className="input w-sm"
                    placeholder="驳回理由（必填）"
                    value={rejectNotes[d.id] || ""}
                    onChange={(e) => setRejectNotes((m) => ({ ...m, [d.id]: e.target.value }))}
                  />
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    disabled={busy || !(rejectNotes[d.id] || "").trim()}
                    onClick={() => {
                      const reason = (rejectNotes[d.id] || "").trim();
                      setConfirmAct({
                        title: `确认驳回「${d.title}」？`,
                        body: `驳回理由「${reason}」会写入审计留痕；驳回后该草稿不可再审，需修改后重新上传。`,
                        confirmLabel: "确认驳回",
                        run: () => api.kbReview(d.id, { status: "rejected", review_note: reason }),
                        okMsg: `「${d.title}」已驳回，理由留痕`,
                      });
                    }}
                  >
                    驳回
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="card" data-zone="admin">
            <div className="card-head">
              <div className="card-title">
                <span className="icon-badge ib-sage"><IconSprout /></span>
                <div className="k">已确认·可检索</div>
              </div>
              <span className="chip">{confirmed.length} 份</span>
            </div>
            {confirmed.length === 0 && <p className="muted mb-0">还没有已确认文档。</p>}
            {confirmed.map((d) => (
              <div className="tip-row" key={d.id}>
                <DocHead d={d} onPeek={setPeek} />
                <div className="row mt-2">
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    disabled={busy}
                    onClick={() => setConfirmAct({
                      title: `确认废弃「${d.title}」？`,
                      body: "废弃后该文档会立刻退出问答检索（历史审计与文本留痕保留，不会物理删除）。",
                      confirmLabel: "确认废弃",
                      run: () => api.kbReview(d.id, { status: "retired" }),
                      okMsg: `「${d.title}」已废弃，不再检索`,
                    })}
                  >
                    废弃
                  </button>
                </div>
              </div>
            ))}
            {closed.length > 0 && (
              <details className="mt-2">
                <summary className="muted">已驳回 / 已废弃（{closed.length}，留痕不删）</summary>
                {closed.map((d) => (
                  <div className="tip-row" key={d.id}>
                    <DocHead d={d} onPeek={setPeek} />
                    {d.review_note && <p className="clay mt-1 mb-0 text-sm">驳回理由：{d.review_note}</p>}
                  </div>
                ))}
              </details>
            )}
          </div>
        </>
      )}

      {err && <p className="err-line mt-2" role="alert">{err}</p>}
      {msg && <p className="ok-line mt-2" role="status">{msg}</p>}
      {peek && <DocPeek docId={peek} onClose={() => setPeek("")} onChanged={(m) => { setMsg(m); load(); }} />}
      <ConfirmDialog
        open={confirmAct !== null}
        title={confirmAct?.title ?? ""}
        body={confirmAct?.body ?? ""}
        confirmLabel={confirmAct?.confirmLabel ?? "确认"}
        danger
        busy={busy}
        onCancel={() => setConfirmAct(null)}
        onConfirm={() => {
          if (!confirmAct) return;
          const act = confirmAct;
          setConfirmAct(null);
          void run(act.run, act.okMsg);
        }}
      />
    </section>
  );
}
