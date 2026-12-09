"use client";

import { useEffect, useRef, useState } from "react";
import { api, errText, type UsageStats } from "../../lib/api";
import { BrandLogo, IconPaperclip } from "../Icon";

type AdminTab = "accounts" | "persons" | "qa" | "tips" | "consent" | "kb" | "usage" | "audit";

interface Action { label: string; tab: AdminTab }
interface DocRef { name: string; chars: number; format: string; text: string }
interface Msg { role: "me" | "agent"; text: string; docName?: string; lines?: string[]; actions?: Action[] }

const SUGGEST = [
  "本周使用情况怎么样？",
  "有哪些要处理的事？",
  "哪些老人授权不全？",
  "档案还缺哪些字段？",
  "知识库驳回后怎么处理？",
];

/** 管理助手：只读管理数据、扫待办、答流程问题；不替管理员做决定、不用账号维度考核。 */
export default function AdminAssistant({ onGo }: { onGo: (tab: AdminTab) => void }) {
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [doc, setDoc] = useState<DocRef | null>(null);
  const [docBusy, setDocBusy] = useState(false);
  const [docErr, setDocErr] = useState("");
  const endRef = useRef<HTMLDivElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, busy, open]);

  useEffect(() => {
    if (open && msgs.length === 0) {
      setMsgs([{
        role: "agent",
        text: "我是管理助手。可以帮你查使用情况、扫待处理事项、检查授权和档案缺口，也支持上传文件即时分析与制度问答。",
        lines: ["我只看聚合数据，不做员工考核，也不替你做决定；上传的临时文件仅作本次分析、不落库。"],
      }]);
    }
  }, [open, msgs.length]);

  async function pickFile(f: File | null) {
    if (!f) return;
    if (f.size > 8 * 1024 * 1024) { setDocErr("文件超过 8MB，请精简后再传"); return; }
    setDocBusy(true); setDocErr("");
    try {
      const r = await api.qaDoc(f);
      setDoc({ name: r.name, chars: r.chars, format: r.format, text: r.text });
    } catch (e) {
      setDoc(null);
      setDocErr(errText(e));
    } finally { setDocBusy(false); }
  }

  async function ask(q: string) {
    const question = q.trim() || (doc ? "请帮我总结分析这份文件的主要内容与关键注意事项" : "");
    if (!question || busy) return;
    const attached = doc;
    setBusy(true); setInput(""); setDocErr("");
    setMsgs((m) => [...m, { role: "me", text: question, docName: attached?.name }]);
    try {
      const reply = attached ? await docAnswer(question, attached) : await answer(question);
      setMsgs((m) => [...m, reply]);
    } catch (e) {
      setMsgs((m) => [...m, { role: "agent", text: "处理时出错了：" + errText(e) }]);
    } finally { setBusy(false); }
  }

  async function docAnswer(question: string, attached: DocRef): Promise<Msg> {
    const r = await api.qaAsk(question, [], null, attached.text.slice(0, 8000));
    if (!r.answered || !r.answer) {
      return {
        role: "agent",
        text: `基于「${attached.name}」暂时没法给出把握回答：`,
        lines: [r.refused_reason ?? "文件中未找到足够信息或触及安全边界。", ...(r.professional_note ? [r.professional_note] : [])],
      };
    }
    const lines = [r.answer];
    if (r.sources.length) lines.push("出处：" + r.sources.slice(0, 3).map((s) => s.title).join("；"));
    if (r.professional_note) lines.push(r.professional_note);
    return {
      role: "agent",
      text: `文档「${attached.name}」分析结果：`,
      lines,
      actions: [{ label: "打开智能问答", tab: "qa" }],
    };
  }

  async function answer(q: string): Promise<Msg> {
    const t = q.toLowerCase();
    if (/使用|统计|数据|率|会话|一周|本周/.test(q)) return await usageMsg();
    if (/待办|待处理|要处理|复核|队列/.test(q)) return await todoMsg();
    if (/授权|同意|撤回|代签|告知/.test(q)) return await consentMsg();
    if (/档案|缺|补全|字段/.test(q)) return await profileMsg();
    if (/待跟进|随访|超期|认领/.test(q)) return await followupMsg();
    if (/怎么|如何|流程|步骤|驳回|上传|审核|账号|密码|停用|备份|恢复|伦理|留痕|问责/.test(q)) return helpMsg(q);
    void t;
    const kb = await kbAnswer(q);
    if (kb) return kb;
    return {
      role: "agent",
      text: "我可以帮你做这些：",
      lines: ["· 使用情况汇总（7 天）", "· 待处理事项扫描（提示复核/知识库待审/授权缺口）",
        "· 档案完整性体检", "· 待跟进超期检查", "· 管理台操作流程问答"],
      actions: [{ label: "先扫一遍待办", tab: "tips" }],
    };
  }

  /** 知识库优先：护理与制度类问题先问已确认知识库（带出处），查不到再退回功能清单。 */
  async function kbAnswer(question: string): Promise<Msg | null> {
    try {
      const r = await api.qaAsk(question, [], null);
      if (!r.answer || r.mode === "refused") return null;
      const lines = [r.answer];
      if (r.sources.length) lines.push("出处：" + r.sources.slice(0, 3).map((s) => s.title).join("；"));
      if (r.professional_note) lines.push(r.professional_note);
      return { role: "agent", text: "知识库查到：", lines, actions: [{ label: "打开智能问答", tab: "qa" }] };
    } catch { return null; }
  }

  async function usageMsg(): Promise<Msg> {
    const s = await api.usageStats(7);
    const t: UsageStats["totals"] = s.totals;
    const f = (v: number | null, n: number) => (v == null ? `样本不足（n=${n}）` : `${Math.round(v * 100)}%`);
    const lines = [
      `窗口 ${s.window_days} 天：交互会话 ${t.sessions} 次，结构化记录 ${t.structured_records} 条，反馈 ${t.feedback} 条。`,
      `反馈率 ${f(t.feedback_rate, t.sessions)}，意图纠正 ${t.intent_corrections} 次，动作满意率 ${f(t.satisfied_rate, t.action_evals)}。`,
      `安全门禁触发 ${t.safety_hold} 次（0=未触发）；低置信 ${t.low_confidence} 次。`,
      `一周真实交互门槛（≥${s.week_target.target_n}）：${s.week_target.met == null ? "非 7 天窗口不判定" : s.week_target.met ? "已达标" : "未达标"}（${s.week_target.sessions_in_window} 条）。`,
      "口径：只做机构/老人/类别聚合，没有账号维度，不作员工考核、评分或排名。",
    ];
    if (s.days_with_data <= 1) lines.push("注意：窗口内只有 ≤1 天有数据，7/14/30 天切换结果会相同，属数据不足。");
    return { role: "agent", text: "使用概况：", lines, actions: [{ label: "打开使用概览", tab: "usage" }] };
  }

  async function todoMsg(): Promise<Msg> {
    const [tips, kb, consent, persons] = await Promise.all([
      api.tipsPending(), api.kbDocuments(), api.consentOverview(), api.persons(),
    ]);
    const draftKb = kb.documents.filter((d) => d.status === "draft").length;
    const noText = consent.overview.filter((r) => r.kinds.text !== "given");
    const missing = persons.persons.filter((p) => !p.birth_year || !p.history?.length || !p.dysphagia);
    const lines = [
      `提示复核待处理：${tips.count} 条。`,
      `知识库待审核文档：${draftKb} 份。`,
      `未完成文本授权（不可调用云端辅助）：${noText.length} 位老人。`,
      `档案关键字段不全（年龄/病史/吞咽）：${missing.length} 位。`,
    ];
    const actions: Action[] = [];
    if (tips.count > 0) actions.push({ label: "去复核提示", tab: "tips" });
    if (draftKb > 0) actions.push({ label: "去审核知识库", tab: "kb" });
    if (noText.length > 0) actions.push({ label: "去登记授权", tab: "consent" });
    if (missing.length > 0) actions.push({ label: "去补档案", tab: "persons" });
    if (actions.length === 0) lines.push("目前没有积压事项。");
    return { role: "agent", text: "待处理事项：", lines, actions };
  }

  async function consentMsg(): Promise<Msg> {
    const r = await api.consentOverview();
    const bad = r.overview.filter((x) => x.kinds.text !== "given");
    if (bad.length === 0) return { role: "agent", text: "所有老人的文本授权都已完成。", lines: [r.note] };
    return {
      role: "agent",
      text: `有 ${bad.length} 位老人文本授权未完成：`,
      lines: bad.map((x) => `${x.name}${x.bed_no ? `（${x.bed_no} 床）` : ""}：文本 ${x.kinds.text === "given" ? "已同意" : x.kinds.text}、语音 ${x.kinds.voice}、案例 ${x.kinds.case}`),
      actions: [{ label: "打开授权登记", tab: "consent" }],
    };
  }

  async function profileMsg(): Promise<Msg> {
    const r = await api.persons();
    const missing = r.persons.map((p) => {
      const lack: string[] = [];
      if (!p.birth_year) lack.push("年龄");
      if (!p.history?.length) lack.push("既往病史");
      if (!p.dysphagia) lack.push("吞咽等级");
      if (!p.diet_taboo) lack.push("饮食禁忌");
      return { p, lack };
    }).filter((x) => x.lack.length > 0);
    if (missing.length === 0) return { role: "agent", text: "所有老人档案的关键字段都已填写。" };
    return {
      role: "agent",
      text: `有 ${missing.length} 位老人档案不全：`,
      lines: missing.map((x) => `${x.p.name}：缺 ${x.lack.join("、")}`),
      actions: [{ label: "打开档案", tab: "persons" }],
    };
  }

  async function followupMsg(): Promise<Msg> {
    const persons = (await api.persons()).persons;
    const today = new Date().toISOString().slice(0, 10);
    const rows: string[] = [];
    for (const p of persons) {
      try {
        const h = await api.handover(p.id);
        for (const f of h.open_followups) {
          const late = f.followup_due && f.followup_due < today;
          if (late || f.followup_escalated === 1 || f.alert === 1) {
            rows.push(`${p.name}：${f.action}${f.followup_due ? `（截止 ${f.followup_due}${late ? "，已超期" : ""}）` : ""}${f.claimed_by ? ` 已认领（${f.claimed_by}）` : " 未认领"}`);
          }
        }
      } catch { /* 单人失败跳过 */ }
    }
    if (rows.length === 0) return { role: "agent", text: "没有超期或升级未办的待跟进。", lines: ["提醒：待跟进只能由值班护理员在手机端认领/办结。"] };
    return { role: "agent", text: `有 ${rows.length} 条待跟进需要关注：`, lines: rows.slice(0, 8), actions: [{ label: "查看留痕", tab: "audit" }] };
  }

  function helpMsg(q: string): Msg {
    if (/账号|密码|停用|新建|重置/.test(q)) {
      return { role: "agent", text: "账号管理：", lines: [
        "1. 管理台 → 账号 → 新建账号，填用户名/显示名/角色/初始密码。",
        "2. 初始密码交给本人，首次登录会强制修改，未改密前其他功能不可用。",
        "3. 停用/启用即时生效；重置密码后同样强制改密。当前登录账号不能停用自己。",
      ], actions: [{ label: "打开账号", tab: "accounts" }] };
    }
    if (/知识库|上传|驳回|审核|文档/.test(q)) {
      return { role: "agent", text: "知识库审核：", lines: [
        "1. 上传后进入「待审核」，必须勾选「我已逐条审阅内容」才能通过。",
        "2. 驳回必须填理由，只驳回草稿；驳回后需重新上传，不能直接再审。",
        "3. 未审核文档永远不进检索；模拟演示文档在正式环境会被拒收。",
      ], actions: [{ label: "打开知识库", tab: "kb" }] };
    }
    if (/授权|同意|撤回|代签|伦理/.test(q)) {
      return { role: "agent", text: "授权登记：", lines: [
        "1. 每位老人需分别登记文本/语音/案例三类授权。",
        "2. 未授权或已撤回时，服务端会硬拒绝调用云模型/老人录音。",
        "3. 老人录音还需伦理审查结论；代签需填监护人姓名与关系。",
        "4. 撤回授权立即生效，历史留痕保留。",
      ], actions: [{ label: "打开授权与模型", tab: "consent" }] };
    }
    if (/案例|退役|废弃|重复/.test(q)) {
      return { role: "agent", text: "案例处置：", lines: [
        "1. 同文重复的纠正不会重复入库，只在既有案例上加权。",
        "2. 确实要停用某条案例，走「作废+留痕」，不物理删除。",
        "3. 案例只按老人隔离使用，不会跨老人混用。",
      ], actions: [{ label: "查看提示复核", tab: "tips" }] };
    }
    if (/备份|恢复|部署/.test(q)) {
      return { role: "agent", text: "备份与恢复：", lines: [
        "备份在部署文档里：停栈后复制 data/zhiyu.db 与 data/sandbox.db，恢复时替换文件并校验计数。",
        "正式库改动前先备份；演示数据不得混入正式库。",
      ] };
    }
    if (/留痕|问责|谁做/.test(q)) {
      return { role: "agent", text: "留痕说明：", lines: [
        "留痕记录谁在什么时候对什么对象做了什么，供问责检索。",
        "使用概览则只做聚合、无账号维度，两者口径不同。",
      ], actions: [{ label: "打开留痕", tab: "audit" }] };
    }
    if (/使用|统计|率/.test(q)) {
      return { role: "agent", text: "统计口径：", lines: [
        "率的分母 <5 显示样本不足，不造百分比；安全门禁 0 表示未触发。",
        "一周真实交互门槛 ≥30 条只按 7 天窗口判定。",
      ], actions: [{ label: "打开使用概览", tab: "usage" }] };
    }
    return { role: "agent", text: "这个问题我还没有对应的操作说明。可以试试：", lines: ["账号与密码", "知识库审核", "授权登记", "案例处置", "备份与恢复", "统计口径"] };
  }

  return (
    <>
      {!open && (
        <button className="aa-fab" onClick={() => setOpen(true)} aria-label="打开管理助手">
          <BrandLogo size={30} />
          <span>管理助手</span>
        </button>
      )}
      {open && (
        <>
          <div className="aa-mask" onClick={() => setOpen(false)} />
          <aside className="aa-panel" aria-label="管理助手">
            <header className="aa-head">
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <BrandLogo size={30} />
                <div>
                  <div style={{ fontWeight: 700 }}>管理助手</div>
                  <div className="muted" style={{ fontSize: 11.5 }}>只读数据 · 不替你做决定</div>
                </div>
              </div>
              <button className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>关闭</button>
            </header>
            <div className="aa-body">
              {msgs.map((m, i) => (
                <div key={i} className={`aa-msg ${m.role}`}>
                  <div className="aa-bubble">
                    {m.docName && <div className="aa-doc-badge">附件：{m.docName}</div>}
                    <div className="t">{m.text}</div>
                    {m.lines && m.lines.map((l, j) => <div key={j} className="s">{l}</div>)}
                    {m.actions && m.actions.length > 0 && (
                      <div className="aa-actions">
                        {m.actions.map((a) => (
                          <button key={a.label} className="aa-action" onClick={() => { onGo(a.tab); setOpen(false); }}>{a.label} →</button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}
              {busy && <div className="aa-msg agent"><div className="aa-bubble"><span className="aa-typing"><i /><i /><i /></span></div></div>}
              {msgs.length <= 1 && (
                <div className="aa-suggest">
                  {SUGGEST.map((s) => <button key={s} className="aa-chip" onClick={() => void ask(s)}>{s}</button>)}
                </div>
              )}
              <div ref={endRef} />
            </div>
            {docErr && <div className="aa-doc-err" role="alert">{docErr}</div>}
            {doc && (
              <div className="aa-docchip">
                <IconPaperclip size={14} />
                <span className="aa-docchip-txt" title={doc.name}>
                  {doc.name}（{doc.chars} 字，不落库）
                </span>
                <button type="button" className="aa-docchip-btn" disabled={busy}
                        onClick={() => void ask("请帮我总结分析这份文件的主要内容与关键注意事项")}>分析</button>
                <button type="button" className="aa-docchip-rm" onClick={() => setDoc(null)}>去掉</button>
              </div>
            )}
            <footer className="aa-foot">
              <input ref={fileRef} type="file" accept=".txt,.md,.markdown,.csv,.json,.log,.pdf,.docx" style={{ display: "none" }}
                     onChange={(e) => { void pickFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
              <button type="button" className="aa-attach" aria-label="上传文件分析" title="上传文件分析（PDF/Word/MD/TXT，≤8MB）"
                      disabled={busy || docBusy} onClick={() => fileRef.current?.click()}>
                <IconPaperclip size={17} />
              </button>
              <input className="aa-input" value={input} disabled={busy || docBusy}
                     onChange={(e) => setInput(e.target.value)}
                     onKeyDown={(e) => { if (e.key === "Enter") void ask(input); }}
                     placeholder={docBusy ? "正在解析文件…" : doc ? "针对这份文件提问，或直接点发送分析…" : "问我：使用情况 / 待办 / 授权 / 传文件分析…"} />
              <button className="aa-send" disabled={busy || docBusy || (!input.trim() && !doc)} onClick={() => void ask(input)}>发送</button>
            </footer>
          </aside>
        </>
      )}
    </>
  );
}