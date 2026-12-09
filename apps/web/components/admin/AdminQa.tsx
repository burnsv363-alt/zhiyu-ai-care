"use client";

import { useEffect, useRef, useState } from "react";
import { api, errText, type QaAnswer } from "../../lib/api";
import MicButton from "../mobile/MicButton";
import { IconPaperclip } from "../Icon";
import { IllustEmptyQa } from "../ui/Illustrations";

interface DocRef { name: string; chars: number; chunks: number; format: string; text: string }
type Turn = { id: string; q: string; a: QaAnswer | null; docName?: string; err?: string };

const EXAMPLES = [
  "我们机构探视时间是几点到几点？需要登记吗？",
  "老人的隐私数据你们怎么处理？谁能看？",
  "老人噎食了怎么办？",
  "卧床老人翻身要注意什么？",
  "高血压老人日常照护注意什么？",
  "老人一直说想回家怎么安抚？",
];

const MODE_LABEL: Record<QaAnswer["mode"], string> = {
  model_fallback: "通用常识兜底（未联网核实）",
  kb_offline: "本地知识库原文",
  kb_online: "知识库 + 模型整理",
  net_offline: "白名单网页摘要",
  net_online: "白名单联网 + 模型整理",
  doc_online: "上传资料 + 模型整理",
  doc_offline: "上传资料原文摘录",
  refused: "未作答",
};

function newId() { return Math.random().toString(36).slice(2, 9); }

/** 管理端智能问答：只用已确认的知识库（护理/系统）+ 白名单联网，回答带出处；不编造。 */
export default function AdminQa() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [doc, setDoc] = useState<DocRef | null>(null);
  const [docBusy, setDocBusy] = useState(false);
  const [docErr, setDocErr] = useState("");
  const endRef = useRef<HTMLDivElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [turns, busy]);

  async function pickFile(f: File | null) {
    if (!f) return;
    if (f.size > 8 * 1024 * 1024) {
      setDocErr("文件超过 8MB，请精简后再上传分析");
      return;
    }
    setDocBusy(true);
    setDocErr("");
    try {
      const r = await api.qaDoc(f);
      setDoc({ name: r.name, chars: r.chars, chunks: r.chunks, format: r.format, text: r.text });
    } catch (e) {
      setDoc(null);
      setDocErr(errText(e));
    } finally {
      setDocBusy(false);
    }
  }

  async function ask(text: string) {
    const question = text.trim() || (doc ? "请结合这份文件内容，总结核心要点和注意事项" : "");
    if (!question || busy) return;
    const id = newId();
    const history = turns
      .filter((t) => t.a?.answer)
      .slice(-4)
      .map((t) => ({ question: t.q, answer: (t.a as QaAnswer).answer.slice(0, 400) }));
    const reference = doc ? doc.text.slice(0, 8000) : null;
    const docName = doc?.name;
    setBusy(true);
    setInput("");
    setDocErr("");
    setTurns((prev) => [...prev, { id, q: question, a: null, docName }]);
    try {
      const a = await api.qaAsk(question, history, null, reference);
      setTurns((prev) => prev.map((t) => (t.id === id ? { ...t, a } : t)));
    } catch (e) {
      setTurns((prev) => prev.map((t) => (t.id === id ? { ...t, err: errText(e) } : t)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="k">智能问答</div>
          <span className="chip">只答已审核的知识库 + 白名单网页</span>
        </div>
        <p className="muted" style={{ fontSize: 13, margin: "0 0 12px", lineHeight: 1.7 }}>
          问机构制度、隐私政策、护理操作，或上传临时文件（PDF / Word / Markdown / TXT，≤ 8MB）即时分析都可以。
          临时文件仅随本次提问分析，不落库；要长期沉淀请到「知识库」上传并人工审核。
        </p>
        <div className="adq-examples">
          {EXAMPLES.map((q) => (
            <button key={q} className="adq-chip" disabled={busy} onClick={() => void ask(q)}>{q}</button>
          ))}
        </div>
      </div>

      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="k">对话</div>
          <div className="row">
            <span className="chip">{turns.length} 问</span>
            <button className="btn btn-ghost btn-sm"
                    disabled={busy || turns.length === 0}
                    onClick={() => setTurns([])}>清空</button>
          </div>
        </div>

        {turns.length === 0 && (
          <div className="adq-empty">
            <IllustEmptyQa size={88} />
            <span>还没问过。点上面任意一个问题试试，或直接在下面输入。</span>
          </div>
        )}

        <div className="adq-flow">
          {turns.map((t) => (
            <div key={t.id} className="adq-turn">
              <div className="adq-q">
                {t.docName && <div className="adq-q-doc">附件：{t.docName}</div>}
                {t.q}
              </div>
              {!t.a && !t.err && <div className="adq-a pending">正在查知识库…</div>}
              {t.err && <div className="adq-a err">出错了：{t.err}</div>}
              {t.a && (
                <div className={"adq-a" + (t.a.answered ? "" : " refused")}>
                  <div className="adq-mode">
                    <span className="chip">{MODE_LABEL[t.a.mode]}</span>
                    {t.a.domain === "sensitive" && <span className="chip" data-status="pending">敏感域</span>}
                  </div>
                  {t.a.answered ? (
                    <div className="adq-text">{t.a.answer}</div>
                  ) : (
                    <div className="adq-text">
                      <strong>这个问题没有把握回答。</strong>
                      {t.a.refused_reason ? <div className="muted">原因：{t.a.refused_reason}</div> : null}
                    </div>
                  )}
                  {t.a.sources.length > 0 && (
                    <div className="adq-src">
                      <span className="muted">出处：</span>
                      {t.a.sources.map((s, i) => (
                        <span key={s.id + i} className="adq-srcitem">
                          {s.url ? <a href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a> : (s.title || s.id)}
                        </span>
                      ))}
                    </div>
                  )}
                  {t.a.professional_note && <div className="adq-note">{t.a.professional_note}</div>}
                  {t.a.disclaimer && <div className="adq-note">以上为公开资料摘要，涉及用药与处置以医嘱与机构流程为准。</div>}
                </div>
              )}
            </div>
          ))}
          <div ref={endRef} />
        </div>

        {docErr && <p className="err-line" role="alert" style={{ marginTop: 10, marginBottom: 0 }}>{docErr}</p>}

        {doc && (
          <div className="adq-docchip">
            <IconPaperclip size={15} />
            <span>
              已解析 <b>{doc.name}</b>（{doc.chars} 字 · {doc.chunks} 段 · {doc.format}，仅随本次提问分析，不落库）
            </span>
            <button type="button" className="adq-doc-act" disabled={busy}
                    onClick={() => void ask("请结合这份文件内容，总结核心要点和注意事项")}>
              一键分析
            </button>
            <button type="button" className="adq-doc-rm" onClick={() => setDoc(null)}>去掉</button>
          </div>
        )}

        <div className="adq-composer">
          <MicButton compact disabled={busy} onAdopt={(text) => setInput(text)} />
          <input ref={fileRef} type="file" accept=".txt,.md,.markdown,.csv,.json,.log,.pdf,.docx" style={{ display: "none" }}
                 onChange={(e) => { void pickFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
          <button type="button" className="adq-attach" aria-label="上传文件分析" title="上传文件分析（支持 PDF/Word/MD/TXT，≤8MB）"
                  disabled={busy || docBusy} onClick={() => fileRef.current?.click()}>
            <IconPaperclip size={18} />
          </button>
          <input className="input"
                 placeholder={docBusy ? "正在解析文件…" : doc ? `基于「${doc.name}」提问，或直接点提问总结要点` : "问一个制度或护理问题，或点击左侧回形针上传文件分析"}
                 value={input} disabled={busy || docBusy}
                 onChange={(e) => setInput(e.target.value)}
                 onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(input); } }} />
          <button className="btn btn-main" disabled={busy || docBusy || (!input.trim() && !doc)} onClick={() => void ask(input)}>
            {busy ? "查询中…" : "提问"}
          </button>
        </div>
      </div>
    </>
  );
}
