"use client";

import type { CaseRow, ChatAnswer, FamilyVoice, Person, VoiceMeta } from "../../lib/api";
import { displayName } from "../../lib/mobile";
import { ElderAvatar } from "../ui";
import { IllustWelcomeWave } from "../ui/Illustrations";
import { BrandLogo, IconCheck, IconSpeaker, IconWarn } from "../Icon";

export type WorkbenchSrc = "voice" | "staff" | "quick";

export interface WorkbenchTurn {
  id: string;
  src: WorkbenchSrc;
  text: string;
  meta: VoiceMeta;
  answer: ChatAnswer | null;
  err: string;
}

const SRC_LABEL: Record<WorkbenchSrc, string> = {
  voice: "语音转写",
  staff: "我写的",
  quick: "快捷提问",
};

function timeGreeting(): string {
  const h = new Date().getHours();
  if (h < 6) return "夜班辛苦了";
  if (h < 11) return "早安 · 晨间照护";
  if (h < 14) return "午安 · 午间照护";
  if (h < 18) return "下午好 · 日间照护";
  return "晚上好 · 晚间照护";
}

function glanceTags(p: Person | null): Array<{ label: string; tone?: "warn" | "rose" }> {
  if (!p) return [];
  const tags: Array<{ label: string; tone?: "warn" | "rose" }> = [];
  if (p.bed_no) tags.push({ label: `${p.bed_no} 床` });
  if (p.care_level) tags.push({ label: p.care_level });
  if (p.dysphagia && p.dysphagia !== "无") tags.push({ label: `吞咽：${p.dysphagia}`, tone: "warn" });
  if (p.diet_texture && p.diet_texture !== "普食") tags.push({ label: p.diet_texture, tone: "warn" });
  if (p.allergies && p.allergies !== "无") tags.push({ label: `过敏：${p.allergies}`, tone: "rose" });
  return tags.slice(0, 4);
}

/** 护理员工作台对话流：欢迎卡 + 每一轮原话/答复卡 + 案例库草稿确认卡。 */
/** 暖心陪伴快捷安抚语：严格避开虚假承诺与医疗指令，供护理员一键以亲情音色播报。 */
const COMFORT_SCRIPTS: ReadonlyArray<{ title: string; text: (name: string) => string }> = [
  {
    title: "想家安抚",
    text: (name) => `${name}，别着急，家里人都挂念着您，您先安心歇一会儿，有事随时跟身边护理员说。`,
  },
  {
    title: "提醒喝温水",
    text: (name) => `${name}，天凉了记得小口喝点温水，慢慢喝，暖暖身子。`,
  },
  {
    title: "睡前安心",
    text: (name) => `${name}，夜里放心睡个好觉，屋里暖和着呢，明天醒来精神满满的。`,
  },
];

export default function WorkbenchTurnList({
  person,
  pr,
  today,
  turns,
  draftCase,
  familyVoice,
  onNavigate,
  onSend,
  onSpeak,
  onOpenFeedback,
  onConfirmDraft,
}: {
  person: Person | null;
  pr: string;
  today: Array<{ ts: string; label: string; text: string; href?: string }>;
  turns: WorkbenchTurn[];
  draftCase: CaseRow | null;
  familyVoice: FamilyVoice | null;
  onNavigate: (href: string) => void;
  onSend: (text: string, src: WorkbenchSrc, meta?: VoiceMeta) => void;
  onSpeak: (text: string, preferFamily?: boolean) => void;
  onOpenFeedback: (turn: WorkbenchTurn) => void;
  onConfirmDraft: (ok: boolean) => void;
}) {
  return (
    <>
      {turns.length === 0 && (
        <div className="m2-card m2-welcome">
          <IllustWelcomeWave className="m2-welcome-wave" />
          <div className="m2-greet">
            <span className="m2-greet-dot" aria-hidden="true" />
            <span>{timeGreeting()}</span>
          </div>
          <div className="m2-welcome-head">
            {person && <ElderAvatar name={displayName(person)} seed={person.id} size={42} />}
            <div>
              <div className="m2-card-title m-0">
                {person ? `${displayName(person)}，${pr}说了什么？` : "说了什么？"}
              </div>
              {person && (
                <div className="m2-sub text-xs">
                  {person.bed_no ? `${person.bed_no} 床` : "在院老人"}
                  {person.care_level ? ` · ${person.care_level}` : ""}
                </div>
              )}
            </div>
          </div>
          {glanceTags(person).length > 0 && (
            <div className="m2-glance-tags">
              {glanceTags(person).map((tag) => (
                <span key={tag.label} className={"m2-glance-chip" + (tag.tone ? ` ${tag.tone}` : "")}>
                  {tag.label}
                </span>
              ))}
            </div>
          )}
          <p className="m2-sub">
            按住左下角麦克风说一句，或直接打字。系统结合{pr}的档案、近期记录和已验证做法，给出立刻能做的动作与依据。
          </p>
          {today.length > 0 && (
            <>
              <div className="m2-label">今天的{pr}</div>
              {today.map((r, i) => (
                <button key={i} type="button" className="m2-today-row" onClick={() => r.href && onNavigate(r.href)}>
                  <span className="ts">{r.ts}</span>
                  <span className="lb">{r.label}</span>
                  <span className="tx">{r.text}</span>
                </button>
              ))}
            </>
          )}
          {person && (
            <>
              <div className="m2-label">
                暖心陪伴 · 一键安抚播报{familyVoice ? `（优先「${familyVoice.relation_label}」亲情音色）` : "（系统朗读）"}
              </div>
              <div className="m2-examples">
                {COMFORT_SCRIPTS.map((item) => (
                  <button
                    key={item.title}
                    type="button"
                    className="m2-example"
                    onClick={() => onSpeak(item.text(displayName(person)))}
                  >
                    <span>{item.title}</span>
                    <IconSpeaker size={15} />
                  </button>
                ))}
              </div>
            </>
          )}
          <div className="m2-label">没想好怎么开口？点一句试试</div>
          <div className="m2-examples">
            {["我不想吃饭", "我想回家", "被子太薄，冷", "扶我起来坐会儿"].map((x) => (
              <button key={x} type="button" className="m2-example" onClick={() => onSend(x, "quick")}>
                <span>{x}</span>
                <span className="arr" aria-hidden="true">→</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {turns.map((t) => (
        <div key={t.id} className="m2-turn">
          <div className="m2-turn-user">
            <span className="src">{SRC_LABEL[t.src]}</span>
            {t.text}
          </div>
          {t.answer ? (
            <div className={"m2-turn-ai" + (t.answer.risk === "L1" ? " l1" : "")}>
              <div className="m2-ai-head">
                <span className="m2-ai-head-l">
                  {t.answer.risk === "L1" ? <IconWarn size={18} /> : <BrandLogo size={20} />}
                  <span>{t.answer.risk === "L1" ? "先别动，按这个来" : "可以这样回应"}</span>
                </span>
                <span className={"m2-ai-tag" + (t.answer.risk === "L1" ? " l1" : t.answer.source === "model" ? "" : " rule")}>
                  {t.answer.risk === "L1" ? "紧急 L1" : t.answer.source === "model" ? "AI 整理" : "案例库"}
                </span>
              </div>
              <p className="m2-reply">{t.answer.reply}</p>
              {t.answer.actions.length > 0 && (
                <ol className="m2-actions">
                  {t.answer.actions.map((a) => <li key={a}>{a}</li>)}
                </ol>
              )}
              {t.answer.question && <p className="m2-sub mt-2">可以再问一句：{t.answer.question}</p>}
              {t.answer.basis.length > 0 && (
                <div className="m2-basis">依据：{t.answer.basis.map((b) => b.text).join("｜")}</div>
              )}
              <div className="m2-turn-tools">
                <button
                  type="button"
                  onClick={() => onSpeak([t.answer!.reply, ...t.answer!.actions].join("。"), t.answer!.risk !== "L1")}
                >
                  <IconSpeaker size={15} />
                  <span>
                    {t.answer.risk === "L1"
                      ? "立即朗读处置"
                      : familyVoice
                        ? `用${familyVoice.relation_label}声音念`
                        : `念给${pr}听`}
                  </span>
                </button>
                <button type="button" onClick={() => onOpenFeedback(t)}>
                  <IconCheck size={15} />
                  <span>记下结果</span>
                </button>
              </div>
              <div className="m2-src">
                {t.answer.source === "model"
                  ? "AI 结合这位老人的档案与记录生成 · 建议可不用"
                  : "来自这位老人的案例库与规则 · 建议可不用"}
              </div>
            </div>
          ) : t.err ? (
            <div className="m2-turn-ai">
              <p className="m2-err">{t.err}</p>
              <div className="m2-turn-tools">
                <button type="button" onClick={() => onSend(t.text, t.src, t.meta)}>重试</button>
              </div>
            </div>
          ) : (
            <div className="m2-turn-ai pending">
              <span className="m2-dots" aria-hidden="true"><span /><span /><span /></span>
              <span>正在结合档案整理建议…</span>
            </div>
          )}
        </div>
      ))}

      {draftCase && (
        <div className="m2-alert-card info">
          <div className="t">要不要把这条做法存进案例库？</div>
          <p className="mt-1 mb-2">{draftCase.action}</p>
          <div className="m2-sheet-actions mt-0">
            <button type="button" className="m2-secondary-btn" onClick={() => onConfirmDraft(false)}>先不存</button>
            <button type="button" className="m2-primary-btn" onClick={() => onConfirmDraft(true)}>存入案例库</button>
          </div>
        </div>
      )}
    </>
  );
}
