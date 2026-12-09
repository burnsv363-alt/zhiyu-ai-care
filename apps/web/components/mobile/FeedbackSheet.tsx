"use client";

import { Popup } from "antd-mobile";
import type { IntentMatch } from "../../lib/api";

/** 护理员端「记下结果」底部抽屉：意图核对 / 效果反馈 / 关键动作回读闸。 */
export default function FeedbackSheet({
  open,
  busy,
  match,
  fbKind,
  setFbKind,
  actualCat,
  setActualCat,
  satisfied,
  setSatisfied,
  note,
  setNote,
  readbackPrompt,
  readbackOk,
  setReadbackOk,
  checked,
  setChecked,
  onClose,
  onSave,
}: {
  open: boolean;
  busy: boolean;
  match: IntentMatch | null;
  fbKind: "action_eval" | "intent_correction";
  setFbKind: (v: "action_eval" | "intent_correction") => void;
  actualCat: string;
  setActualCat: (v: string) => void;
  satisfied: boolean | null;
  setSatisfied: (v: boolean | null) => void;
  note: string;
  setNote: (v: string) => void;
  readbackPrompt: string;
  readbackOk: boolean;
  setReadbackOk: (v: boolean) => void;
  checked: boolean;
  setChecked: (v: boolean) => void;
  onClose: () => void;
  onSave: () => void;
}) {
  return (
    <Popup
      className="m2-popup"
      visible={open}
      position="bottom"
      closeOnMaskClick={false}
      bodyStyle={{ borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: "18px 16px 24px", maxHeight: "80vh", overflow: "auto" }}
    >
      <div className="m2-card-title">记下结果</div>
      <label className="m2-label">推断的意图对吗？</label>
      <div className="m2-tags">
        <button type="button" className="m2-tag" data-on={fbKind === "action_eval"} onClick={() => setFbKind("action_eval")}>
          对，就是这个
        </button>
        <button type="button" className="m2-tag" data-on={fbKind === "intent_correction"} onClick={() => setFbKind("intent_correction")}>
          不太对
        </button>
      </div>
      {fbKind === "intent_correction" && match && (
        <>
          <label className="m2-label">实际更像是</label>
          <div className="m2-tags">
            {match.intent_candidates.map((c) => (
              <button
                key={c.category_id}
                type="button"
                className="m2-tag"
                data-on={actualCat === c.category_id}
                onClick={() => setActualCat(c.category_id)}
              >
                {c.label}
              </button>
            ))}
          </div>
        </>
      )}
      {fbKind === "action_eval" && (
        <>
          <label className="m2-label">老人的反应</label>
          <div className="m2-tags">
            <button type="button" className="m2-tag" data-on={satisfied === true} onClick={() => setSatisfied(true)}>
              好一些了
            </button>
            <button type="button" className="m2-tag" data-on={satisfied === false} onClick={() => setSatisfied(false)}>
              没明显变化
            </button>
          </div>
        </>
      )}
      <label className="m2-label" htmlFor="m-note">补充一句（可选）</label>
      <input
        id="m-note"
        className="m2-input"
        value={note}
        onChange={(e) => setNote(e.target.value)}
        placeholder="例如：吃了小半碗"
        maxLength={200}
      />
      {readbackPrompt && (
        <div className="m2-alert-card warn" role="alert">
          <div className="t">关键动作确认</div>
          <p className="mt-1 mb-2">{readbackPrompt}</p>
          <label className="check-row">
            <input type="checkbox" checked={readbackOk} onChange={(e) => setReadbackOk(e.target.checked)} />
            我已回读，关键动作词无误
          </label>
        </div>
      )}
      <label className="check-row my-3">
        <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
        我已核对，以上属实
      </label>
      <div className="m2-sheet-actions">
        <button type="button" className="m2-secondary-btn" onClick={onClose}>取消</button>
        <button
          type="button"
          className="m2-primary-btn"
          disabled={busy || !checked || (Boolean(readbackPrompt) && !readbackOk)}
          onClick={onSave}
        >
          保存
        </button>
      </div>
    </Popup>
  );
}
