"use client";

import { IllustEmptyRecords } from "../ui/Illustrations";

/** 统一空态：定制插画 + 一句话 + 一个动作（描边按钮）。 */
export default function MobileEmpty({ text, actionLabel, onAction }: {
  text: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <div className="m2-empty2">
      <IllustEmptyRecords size={80} />
      <div>{text}</div>
      {actionLabel && onAction && (
        <button type="button" onClick={onAction}>{actionLabel}</button>
      )}
    </div>
  );
}