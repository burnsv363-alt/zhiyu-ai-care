"use client";

import { useEffect } from "react";
import { IconCheck, IconClose, IconWarn } from "../Icon";

/** 骨架屏：替代白屏闪烁，统一暖云白微光动效。 */
export function Skeleton({
  lines = 3,
  card = false,
}: {
  lines?: number;
  card?: boolean;
}) {
  const widths = ["58%", "92%", "78%", "86%", "64%"];
  const inner = (
    <div className="ui-skel-group" aria-busy="true" aria-label="正在加载">
      {Array.from({ length: lines }).map((_, idx) => (
        <div
          key={idx}
          className="skeleton"
          style={{ width: widths[idx % widths.length], height: idx === 0 ? 18 : 13 }}
        />
      ))}
    </div>
  );
  return card ? <div className="card ui-skel-card">{inner}</div> : inner;
}

const AVATAR_TONES = [
  { bg: "#e3f1f6", fg: "#185970", ring: "#c3dfe9" },
  { bg: "#fcedd9", fg: "#9a5712", ring: "#f1d3ac" },
  { bg: "#e5f4ec", fg: "#1b6b4c", ring: "#bfe3d1" },
  { bg: "#f4eae4", fg: "#824c32", ring: "#e5cfc3" },
] as const;

function hashTone(seed: string) {
  let h = 0;
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) >>> 0;
  return AVATAR_TONES[h % AVATAR_TONES.length];
}

/** 温润莫兰迪老人头像圆章：按姓名/编号稳定着色，避免单调纯灰。 */
export function ElderAvatar({
  name,
  seed,
  size = 34,
}: {
  name: string;
  seed?: string;
  size?: number;
}) {
  const tone = hashTone(seed || name || " elder");
  const ch = (name || "老").trim().slice(0, 1);
  return (
    <span
      className="ui-avatar"
      aria-hidden="true"
      style={{
        width: size,
        height: size,
        fontSize: Math.round(size * 0.44),
        background: tone.bg,
        color: tone.fg,
        borderColor: tone.ring,
      }}
    >
      {ch}
    </span>
  );
}

/** 统一圆点状态徽章。 */
export function StatusBadge({
  tone = "muted",
  children,
}: {
  tone?: "brand" | "ok" | "warn" | "danger" | "muted";
  children: React.ReactNode;
}) {
  return <span className={`ui-badge ui-badge-${tone}`}>{children}</span>;
}

/** 管理台右上角悬浮轻量提示（3.5 秒自动消退，不因页面滚动错过）。 */
export function ToastBar({
  message,
  tone = "ok",
  onClose,
}: {
  message: string;
  tone?: "ok" | "err";
  onClose: () => void;
}) {
  useEffect(() => {
    if (!message) return;
    const t = window.setTimeout(onClose, tone === "err" ? 5000 : 3200);
    return () => window.clearTimeout(t);
  }, [message, tone, onClose]);

  if (!message) return null;
  return (
    <div
      className={`ui-toast ui-toast-${tone}`}
      role={tone === "err" ? "alert" : "status"}
      aria-live="polite"
    >
      <span className="ui-toast-ic">
        {tone === "err" ? <IconWarn size={18} /> : <IconCheck size={18} />}
      </span>
      <span className="ui-toast-txt">{message}</span>
      <button
        type="button"
        className="ui-toast-x"
        aria-label="关闭提示"
        onClick={onClose}
      >
        <IconClose size={15} />
      </button>
    </div>
  );
}

/** 高危操作统一二次确认弹窗（支持 Esc 关闭与遮罩点击取消）。 */
export function ConfirmDialog({
  open,
  title,
  body,
  confirmLabel = "确认",
  cancelLabel = "再想想",
  danger = false,
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  body: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy, onCancel]);

  if (!open) return null;
  return (
    <div
      className="ui-modal-mask"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel();
      }}
    >
      <div className="ui-modal" role="dialog" aria-modal="true" aria-labelledby="ui-confirm-title">
        <div className="ui-modal-head">
          <span className={`ui-modal-ic ${danger ? "danger" : "warn"}`}>
            <IconWarn size={20} />
          </span>
          <h3 id="ui-confirm-title" className="ui-modal-title">{title}</h3>
        </div>
        <p className="ui-modal-body">{body}</p>
        <div className="ui-modal-actions">
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={onCancel}>
            {cancelLabel}
          </button>
          <button
            type="button"
            className={`btn ${danger ? "btn-danger" : "btn-main"}`}
            disabled={busy}
            onClick={onConfirm}
          >
            {busy ? "处理中…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
