"use client";

import { useEffect, useState } from "react";
import { Popup, Toast } from "antd-mobile";
import { api, errText, type KbDocument } from "../../lib/api";
import { Skeleton } from "../ui";

export const KB_STATUS_LABEL: Record<KbDocument["status"], string> = {
  draft: "草稿待人审",
  confirmed: "已确认·可检索",
  retired: "已废弃",
  rejected: "已驳回",
};

export const KB_CATEGORIES = ["急救", "日常护理", "饮食营养", "沟通心理", "制度流程", "其他"] as const;

/** 管理员核对原文：把这份文档切成的每一块摊开看，标题/分类可改（向量不动，检索照旧）。 */
export default function DocPeek({
  docId,
  onClose,
  onChanged,
}: {
  docId: string;
  onClose: () => void;
  onChanged: (msg: string) => void;
}) {
  const [doc, setDoc] = useState<KbDocument | null>(null);
  const [chunks, setChunks] = useState<Array<{ id: string; title: string; content: string; domain: string }>>([]);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("其他");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.kbDocument(docId)
      .then((r) => {
        setDoc(r.document);
        setTitle(r.document.title);
        setCategory(r.document.category);
        setChunks(r.chunks);
      })
      .catch((e) => setErr(errText(e)));
  }, [docId]);

  async function save() {
    setBusy(true);
    setErr("");
    try {
      const r = await api.kbMeta(docId, { title, category });
      Toast.show({ content: "已保存" });
      onChanged(`「${r.title}」已改：分类 ${r.category}`);
      onClose();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Popup
      visible
      position="right"
      onMaskClick={onClose}
      onClose={onClose}
      bodyStyle={{ width: "min(720px, 92vw)", height: "100%", overflowY: "auto", padding: 20, background: "var(--bg)" }}
    >
      <div className="row between">
        <div className="k m-0">文档原文与切块</div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>关闭</button>
      </div>
      {err && <p className="err-line mt-2" role="alert">{err}</p>}
      {!doc && !err && <div className="mt-3"><Skeleton card lines={5} /></div>}
      {doc && (
        <>
          <div className="row my-3">
            <input className="input flex-1" value={title} aria-label="文档标题" onChange={(e) => setTitle(e.target.value)} />
            <select className="input w-xs" value={category} aria-label="文档分类" onChange={(e) => setCategory(e.target.value)}>
              {KB_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <button type="button" className="btn btn-main btn-sm" disabled={busy} onClick={() => void save()}>
              保存标题与分类
            </button>
          </div>
          <p className="muted text-xs mt-0">
            {doc.format} · {doc.chunk_n} 块 · 状态 {KB_STATUS_LABEL[doc.status]} · 文件 {doc.filename || "—"}
          </p>
          <div className="card">
            {chunks.map((c, i) => (
              <div className="tip-row" key={c.id}>
                <p className="m-0 fw-600">{i + 1}. {c.title}</p>
                <p className="muted mt-1 text-sm pre-wrap">{c.content}</p>
              </div>
            ))}
          </div>
          <p className="muted text-xs mt-2">
            改档案/改文档后：个人知识库是实时聚合（改完立刻换），护理与系统知识库要重新上传并人审——旧条目不会自动跟着变。
          </p>
        </>
      )}
    </Popup>
  );
}
