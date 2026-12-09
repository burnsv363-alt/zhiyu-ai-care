"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Dialog, Popup, Toast } from "antd-mobile";
import { api, errText, isUnauthorized, type Person, type QaAnswer, type QaMeta } from "../../lib/api";
import { usePersons } from "../../lib/usePersons";
import ElderPicker from "./ElderPicker";
import MobileAppBar from "./MobileAppBar";
import MicButton from "./MicButton";
import { IconClose, IconHeart, IconPaperclip, IconPlus, IconShield, IconSpeaker, IconSpeakerOff, IconSprout, IconTrash } from "../Icon";
import { IllustEmptyQa } from "../ui/Illustrations";

interface Turn { q: string; a: QaAnswer | null; err: string }
interface Conv { id: string; title: string; turns: Turn[] }

/** 多会话存在 localStorage：切 Tab、刷新都在，删了才消失。 */
const QA_STORE = "zhiyu.qa.convs.v1";
const QA_READ_KEY = "zhiyu.qa.autoRead.v1";
const MAX_CONV = 10;
const MAX_TURN = 20;

function stopSpeak() {
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}

function newConv(): Conv {
  return { id: "c" + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), title: "新的对话", turns: [] };
}

function isQaAnswer(v: unknown): v is QaAnswer {
  if (v === null || typeof v !== "object") return false;
  const a = v as Record<string, unknown>;
  return typeof a.answered === "boolean" && typeof a.answer === "string" && Array.isArray(a.sources);
}

function isTurn(v: unknown): v is Turn {
  if (v === null || typeof v !== "object") return false;
  const t = v as Record<string, unknown>;
  return typeof t.q === "string" && (t.a === null || isQaAnswer(t.a)) && typeof t.err === "string";
}

function loadConvs(): { convs: Conv[]; active: string } {
  try {
    const raw = localStorage.getItem(QA_STORE);
    if (!raw) return { convs: [], active: "" };
    const parsed: unknown = JSON.parse(raw);
    if (parsed === null || typeof parsed !== "object") return { convs: [], active: "" };
    const rec = parsed as { convs?: unknown; active?: unknown };
    const list: Conv[] = [];
    if (Array.isArray(rec.convs)) {
      for (const item of rec.convs) {
        if (item === null || typeof item !== "object") continue;
        const c = item as Record<string, unknown>;
        if (typeof c.id !== "string" || typeof c.title !== "string" || !Array.isArray(c.turns)) continue;
        list.push({ id: c.id, title: c.title, turns: c.turns.filter(isTurn).slice(-MAX_TURN) });
      }
    }
    const active = typeof rec.active === "string" ? rec.active : (list[0]?.id ?? "");
    return { convs: list.slice(0, MAX_CONV), active };
  } catch {
    return { convs: [], active: "" };
  }
}

const ENTRY_CARDS = [
  { title: "急救", sub: "噎食 · 跌倒", q: "老人噎食了怎么办？", tone: "rose" as const, icon: <IconShield size={20} /> },
  { title: "日常", sub: "翻身 · 进食", q: "卧床老人翻身要注意什么？", tone: "sage" as const, icon: <IconSprout size={20} /> },
  { title: "沟通", sub: "拒食 · 想家", q: "老人一直说想回家怎么安抚？", tone: "amber" as const, icon: <IconHeart size={20} /> },
];

function personAsks(p: Person | null): string[] {
  const out: string[] = [];
  if (p?.dysphagia && p.dysphagia !== "无") out.push("吞咽" + p.dysphagia + "的老人吃饭要注意什么？");
  if (p?.history?.includes("高血压")) out.push("高血压老人日常照护注意什么？");
  if (p?.diet_taboo) out.push("饮食禁忌（" + p.diet_taboo + "）怎么安排餐食？");
  return out.slice(0, 2);
}

/** 上传的文本文件只读成文字，随这一个问题发走，不落库。 */
interface Doc { name: string; chars: number; text: string }

export default function MobileQa() {
  const router = useRouter();
  const { persons, personId, selectPerson } = usePersons();
  const [meta, setMeta] = useState<QaMeta | null>(null);
  const person: Person | null = persons.find((p) => p.id === personId) ?? persons[0] ?? null;

  const [convs, setConvs] = useState<Conv[]>([]);
  const [active, setActive] = useState("");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [about, setAbout] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [doc, setDoc] = useState<Doc | null>(null);
  const [docBusy, setDocBusy] = useState(false);
  const [expand, setExpand] = useState<Record<number, boolean>>({});
  const [autoRead, setAutoRead] = useState(true);
  const autoReadRef = useRef(true);
  const bottom = useRef<HTMLDivElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  // 首次挂载把 localStorage 装进来；没有会话就建一个；同时读取自动朗读偏好
  useEffect(() => {
    const { convs: list, active: act } = loadConvs();
    if (list.length === 0) {
      const c = newConv();
      setConvs([c]); setActive(c.id);
    } else {
      setConvs(list); setActive(act || list[0].id);
    }
    try {
      const saved = localStorage.getItem(QA_READ_KEY);
      if (saved === "0") {
        autoReadRef.current = false;
        setAutoRead(false);
      }
    } catch { /* 忽略 */ }
    return () => { stopSpeak(); };
  }, []);

  function toggleAutoRead() {
    const next = !autoReadRef.current;
    autoReadRef.current = next;
    setAutoRead(next);
    try { localStorage.setItem(QA_READ_KEY, next ? "1" : "0"); } catch { /* 忽略 */ }
    if (!next) {
      stopSpeak();
      Toast.show({ content: "已关闭自动朗读" });
    } else {
      Toast.show({ content: "已开启自动朗读" });
    }
  }

  useEffect(() => {
    if (convs.length === 0) return;
    try { localStorage.setItem(QA_STORE, JSON.stringify({ convs, active })); } catch { /* 忽略 */ }
  }, [convs, active]);

  useEffect(() => { api.qaMeta().then(setMeta).catch(() => setMeta(null)); }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [convs, active, busy]);

  const turns: Turn[] = convs.find((c) => c.id === active)?.turns ?? [];

  function patchTurns(fn: (old: Turn[]) => Turn[]) {
    setConvs((list) => list.map((c) => (c.id === active ? { ...c, turns: fn(c.turns).slice(-MAX_TURN) } : c)));
  }

  function speak(text: string) {
    if (!("speechSynthesis" in window)) { Toast.show({ content: "这个浏览器不支持朗读" }); return; }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text.slice(0, 400));
    u.lang = "zh-CN"; u.rate = 0.95;
    window.speechSynthesis.speak(u);
  }

  async function ask(raw: string) {
    const question = raw.trim();
    if (!question || busy) return;
    if (!active) { const c = newConv(); setConvs([c]); setActive(c.id); return; }
    setBusy(true); setErr(""); setQ("");
    const reference = doc ? doc.text.slice(0, 8000) : null;
    patchTurns((old) => [...old, { q: question, a: null, err: "" }]);
    setConvs((list) => list.map((c) => (c.id === active && (c.title === "新对话" || c.title === "新的对话")
      ? { ...c, title: question.slice(0, 12) } : c)));
    try {
      const history = turns.filter((t) => t.a && t.a.answered).slice(-6)
        .map((t) => ({ question: t.q, answer: t.a!.answer }));
      const a = await api.qaAsk(question, history, personId, reference);
      patchTurns((old) => old.map((t, i) => (i === old.length - 1 ? { ...t, a } : t)));
      if (autoReadRef.current && a.answered) speak(a.answer);
    } catch (e) {
      const msg = errText(e);
      patchTurns((old) => old.map((t, i) => (i === old.length - 1 ? { ...t, err: msg } : t)));
      setErr(msg);
      if (isUnauthorized(e)) router.replace("/login");
    } finally { setBusy(false); }
  }

  function startConv() {
    const c = newConv();
    setConvs((list) => [c, ...list].slice(0, MAX_CONV));
    setActive(c.id);
    setDrawerOpen(false);
  }

  async function delConv(targetId?: string) {
    const id = targetId ?? active;
    if (convs.length <= 1) { Toast.show({ content: "最后一个会话留着吧" }); return; }
    try {
      await Dialog.confirm({ content: "删掉这个会话？删了就找不回来。", confirmText: "删掉", cancelText: "留着" });
      const rest = convs.filter((c) => c.id !== id);
      setConvs(rest);
      if (id === active) setActive(rest[0]?.id ?? "");
    } catch { /* 取消 */ }
  }

  async function pickFile(f: File | null) {
    if (!f) return;
    if (f.size > 8 * 1024 * 1024) { Toast.show({ content: "文件超过 8MB，先截一小段再发" }); return; }
    setDocBusy(true);
    try {
      // 交给服务端解析：PDF/Word/Markdown/TXT 都能读；扫描件会明确回「读不到文字」
      const r = await api.qaDoc(f);
      setDoc({ name: r.name, chars: r.chars, text: r.text });
      Toast.show({ content: `已解析 ${r.chunks} 段（${r.format}），随这一问分析` });
    } catch (e) {
      setDoc(null);
      Toast.show({ content: errText(e) });
    } finally { setDocBusy(false); }
  }

  function verdict() {
    void Dialog.alert({
      content: "这条答案不对的话，请向护士长或医生核实；知识库内容可以在管理台补充，问答不会自己在后台改答案。",
      confirmText: "知道了",
    });
  }

  const activeConv = convs.find((c) => c.id === active);
  const personAskSuggestions = personAsks(person);
  const menuLeft = (
    <button type="button" className="m2-ab-menu" aria-label="打开对话列表" onClick={() => setDrawerOpen(true)}>
      <span aria-hidden="true">☰</span>
      <span>对话</span>
      <span className="m2-ab-cnt">{convs.length}</span>
    </button>
  );
  const aboutAction = (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <button type="button" className="m2-ab-action"
              aria-label={autoRead ? "关掉自动朗读" : "打开自动朗读"}
              onClick={toggleAutoRead}
              style={{ color: autoRead ? "var(--m-primary)" : "var(--m-sub)" }}>
        {autoRead ? <IconSpeaker size={18} /> : <IconSpeakerOff size={18} />}
      </button>
      <button type="button" className="m2-ab-action" onClick={() => setAbout(true)}>关于</button>
    </span>
  );

  return (
    <>
      <MobileAppBar title="护理问答" back={false} left={menuLeft} action={aboutAction} />
      <div className="m2-chatpage">
      <div className="m2-conv-pill-row">
        <ElderPicker persons={persons} personId={personId} onChange={selectPerson} />
        {activeConv && <span className="m2-conv-current" title={activeConv.title}>{activeConv.title}</span>}
      </div>

      <div className="m2-chat" style={{ marginTop: 10 }} aria-live="polite">
        {turns.length === 0 && (
          <div className="m2-entries">
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 4, padding: "6px 0 4px" }}>
              <IllustEmptyQa size={84} />
              <span className="m2-sub">所有回答均标注本地知识库出处，拿不准不硬答</span>
            </div>
            {ENTRY_CARDS.map((c) => (
              <button key={c.title} className="m2-entry" onClick={() => void ask(c.q)}>
                <span className={`m2-entry-ic ${c.tone}`} aria-hidden="true">{c.icon}</span>
                <span className="m2-entry-body">
                  <span className="m2-entry-top">
                    <span className="t">{c.title}</span>
                    <span className="s">{c.sub}</span>
                  </span>
                  <span className="e">{c.q}</span>
                </span>
                <span className="m2-entry-arr" aria-hidden="true">›</span>
              </button>
            ))}
          </div>
        )}
        {turns.map((t, i) => (
          <div key={i} style={{ display: "contents" }}>
            <div className="m2-bubble me">{t.q}</div>
            {!t.a && !t.err && <div className="m2-bubble bot">正在查资料…</div>}
            {t.err && <div className="m2-bubble refuse">没查成：{t.err}</div>}
            {t.a && t.a.answered && (
              <div className="m2-bubble bot m2-answer">
                <div className="concl">{t.a.answer.split("\n")[0]}</div>
                {t.a.answer.split("\n").length > 1 && (
                  <div className="steps">
                    {(expand[i] ? t.a.answer.split("\n").slice(1) : t.a.answer.split("\n").slice(1, 3)).map((line, j) => (
                      <p key={j}>{line}</p>
                    ))}
                  </div>
                )}
                {t.a.personal && (t.a.personal.tips.length > 0 || t.a.personal.cases.length > 0) && (
                  <div className="m2-personal">
                    <b>这位老人（{t.a.personal.name}）的历史做法</b>
                    {t.a.personal.tips.slice(0, 2).map((x, j) => (
                      <p key={"pt" + j}>已确认：{x.content}</p>
                    ))}
                    {t.a.personal.cases.slice(0, 2).map((x, j) => (
                      <p key={"pc" + j}>
                        案例：「{x.expression}」→ {x.action}
                        {x.outcome ? "（" + x.outcome + "）" : ""}
                      </p>
                    ))}
                  </div>
                )}
                {(t.a.sources.length > 0 || t.a.net_mark) && (
                  <div className="src">
                    依据：{t.a.sources.length > 0 ? t.a.sources.map((s) => s.title).join("；") : "联网公开资讯（非机构建议）"}
                  </div>
                )}
                {t.a.disclaimer && <div className="src">以上为通用护理参考，不替代医生判断。</div>}
                <div className="m2-answer-actions">
                  <button onClick={() => speak(t.a!.answer)}>听</button>
                  <button onClick={verdict}>这对吗</button>
                  {t.a.answer.split("\n").length > 3 && (
                    <button onClick={() => setExpand((old) => ({ ...old, [i]: !old[i] }))}>
                      {expand[i] ? "收起" : "展开原文"}
                    </button>
                  )}
                </div>
              </div>
            )}
            {t.a && !t.a.answered && (
              <div className="m2-bubble refuse">
                {t.a.refused_reason ?? "这个问题需要专业人员判断。"}
                {t.a.professional_note && <div style={{ marginTop: 6 }}>{t.a.professional_note}</div>}
              </div>
            )}
          </div>
        ))}
        <div ref={bottom} />
      </div>

      {err && <p className="m2-err" role="alert">{err}</p>}

      {personAskSuggestions.length > 0 && (
        <div className="m2-chips">
          {personAskSuggestions.map((x) => (
            <button key={x} disabled={busy} onClick={() => void ask(x)}>{x}</button>
          ))}
        </div>
      )}

      {doc && (
        <div className="m2-docchip">
          已解析：{doc.name}（{doc.chars} 字，随这一问分析，不落库）
          <button onClick={() => setDoc(null)}>去掉</button>
        </div>
      )}

      {/* 输入条：就地录音 + 传文件 + 发送，不再弹窗 */}
      <div className="m2-composer">
        <MicButton compact personId={personId} disabled={busy} onAdopt={(text) => void ask(text)} />
        <input ref={fileRef} type="file" accept=".txt,.md,.markdown,.csv,.json,.log,.pdf,.docx" style={{ display: "none" }}
               onChange={(e) => { void pickFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
        <button className="m2-attach" aria-label="上传文件" disabled={docBusy}
                onClick={() => fileRef.current?.click()}><IconPaperclip size={18} /></button>
        <input className="m2-input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="问一个护理问题"
               onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(q); } }} />
        <button className="m2-send" disabled={busy || !q.trim()} onClick={() => void ask(q)}>发送</button>
      </div>
      </div>

      <Popup className="m2-popup m2-drawer-popup" visible={drawerOpen} position="left"
             onMaskClick={() => setDrawerOpen(false)} onClose={() => setDrawerOpen(false)}
             bodyStyle={{ width: "78vw", maxWidth: 292, height: "100%" }}>
        <div className="m2-drawer">
          <div className="m2-drawer-head">
            <h3>历史对话（{convs.length}/{MAX_CONV}）</h3>
            <button type="button" className="m2-drawer-close" aria-label="关闭对话列表" onClick={() => setDrawerOpen(false)}>
              <IconClose size={16} />
            </button>
          </div>
          <div className="m2-drawer-act">
            <button type="button" className="m2-drawer-new" onClick={startConv}>
              <IconPlus size={16} />
              <span>新建对话</span>
            </button>
          </div>
          <div className="m2-drawer-list">
            {convs.map((c) => (
              <div key={c.id} className="m2-drawer-item" data-on={c.id === active}>
                <button type="button" className="m2-drawer-btn"
                        onClick={() => { setActive(c.id); setDrawerOpen(false); }}>
                  <span className="m2-drawer-title">{c.title}</span>
                  <span className="m2-drawer-meta">{c.turns.length} 轮问答</span>
                </button>
                {convs.length > 1 && (
                  <button type="button" className="m2-drawer-del" aria-label={`删除 ${c.title}`}
                          onClick={() => void delConv(c.id)}>
                    <IconTrash size={15} />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      </Popup>

      <Popup className="m2-popup" visible={about} position="bottom" onMaskClick={() => setAbout(false)} onClose={() => setAbout(false)}
             bodyStyle={{ borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: "18px 16px 24px" }}>
        <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 8 }}>关于问答</div>
        {meta ? (
          <div className="m2-about">
            <p>生成方式：{meta.llm_available ? "在线生成可用" : "离线：只检索原文"} · {meta.net_enabled ? "可联网（仅权威站点）" : "联网关"}</p>
            {meta.net_enabled && meta.whitelist.length > 0 && <p>联网白名单：{meta.whitelist.join("、")}；非白名单结果一律丢弃。</p>}
            <p>向量服务：{meta.embed_available ? "可用" : "不可用"}</p>
            <p>上传的文本文件只在这一问里当参考资料，不发到知识库、不落库；要长期可用请到管理台上传并人审。</p>
            <p>隐私：问题文本脱敏后才可能进入云端；身份类问题一律不联网。</p>
          </div>
        ) : <p className="m2-sub">正在加载…</p>}
        <button className="m2-primary-btn" style={{ marginTop: 14 }} onClick={() => setAbout(false)}>知道了</button>
      </Popup>
    </>
  );
}
