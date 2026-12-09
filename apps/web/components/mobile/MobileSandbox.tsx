"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Toast } from "antd-mobile";
import { sandboxApi, errText, type CaseRow, type IntentMatch, type Person, type TakeoverView } from "../../lib/api";
import { displayName } from "../../lib/mobile";
import MobileAppBar from "./MobileAppBar";
import { IconFlask } from "../Icon";
import { ElderAvatar } from "../ui";

const KINDS = [
  { id: "intent", label: "练沟通识意图" },
  { id: "record", label: "练记录回读" },
  { id: "takeover", label: "练接手交班" },
] as const;

type Kind = (typeof KINDS)[number]["id"];

const SCENARIOS: Record<string, { intent: string[]; record: string[] }> = {
  "prac-lin": {
    intent: ["缩肩膀发抖，说「冷啊」", "盯着门不说话，有些不安", "突然站不稳，差点摔倒"],
    record: ["帮晚秋披上薄毯并关窗，肩膀很快放松", "晚饭时拒绝喝药，说太苦"],
  },
  "prac-zhou": {
    intent: ["在走廊反复说「我想回家」", "夜里喊房间里有人", "胸口有点闷，迈不动腿"],
    record: ["陪周叔走廊散步两圈，已安抚回屋休息", "走路时脚下打滑，已扶坐下观察"],
  },
  "prac-he": {
    intent: ["把碗推开说「不饿，不吃」", "那啥……那个……凉", "药片吐出来，说太苦了"],
    record: ["给何姨换了软面条，吃了小半碗", "晚上不肯吃降压药，已记录原话并报告护士"],
  },
};

const DEFAULT_SCENARIOS = {
  intent: ["觉得冷，想加件衣服", "不想吃饭", "突然胸口闷"],
  record: ["晚上不肯吃药，已记录并报告护士"],
};

function key(prefix: string) {
  return prefix + "-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 8);
}

const WEIGHT_NOTE = "权重=已确认反馈累计（满意 +1 / 不满意或纠正 −1），不是成功率；只用于排序。";

export default function MobileSandbox() {
  const router = useRouter();
  const [persons, setPersons] = useState<Person[]>([]);
  const [notice, setNotice] = useState("");
  const [personId, setPersonId] = useState("");
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [kind, setKind] = useState<Kind>("intent");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const [match, setMatch] = useState<IntentMatch | null>(null);
  const [actual, setActual] = useState("");
  const [draft, setDraft] = useState<{ id: string; action: string; question: string; needed: boolean } | null>(null);
  const [readbackOk, setReadbackOk] = useState(false);
  const [takeover, setTakeover] = useState<TakeoverView | null>(null);
  const [library, setLibrary] = useState<CaseRow[]>([]);
  const [libOpen, setLibOpen] = useState(false);
  const [done, setDone] = useState("");

  useEffect(() => {
    sandboxApi.persons()
      .then((r) => { setPersons(r.persons); setNotice(r.notice); })
      .catch((e) => setErr(errText(e)));
  }, []);

  useEffect(() => {
    if (!personId) return;
    setStep(2); setMatch(null); setDraft(null); setTakeover(null); setDone(""); setText(""); setActual("");
    sandboxApi.intentCases(personId).then((r) => setLibrary(r.items)).catch(() => setLibrary([]));
  }, [personId]);

  const person = persons.find((p) => p.id === personId) ?? null;
  const sc = SCENARIOS[personId] ?? DEFAULT_SCENARIOS;

  async function run() {
    if (!personId || busy) return;
    setBusy(true); setErr(""); setDone(""); setMatch(null); setDraft(null); setTakeover(null);
    try {
      if (kind === "intent") {
        if (!text.trim()) { setBusy(false); return; }
        const m = await sandboxApi.intentMatch({ person_id: personId, transcript: text.trim() });
        setMatch(m);
        setActual(m.state === "ranked" ? (m.intent_candidates[0]?.category_id ?? "") : "");
      } else if (kind === "record") {
        if (!text.trim()) { setBusy(false); return; }
        const r = await sandboxApi.eventDraft({ person_id: personId, action: text.trim() });
        setDraft({ id: r.draft_id, action: r.card.action, question: r.card.readback.question, needed: r.card.readback.needed });
        setReadbackOk(!r.card.readback.needed);
      } else {
        setTakeover(await sandboxApi.takeover(personId));
      }
      setStep(3);
    } catch (e) { setErr(errText(e)); }
    finally { setBusy(false); }
  }

  async function sendIntentFeedback(ok: boolean) {
    if (!match || !personId) return;
    const topCat = match.intent_candidates[0]?.category_id ?? "other";
    const chosenCat = ok
      ? (match.state === "cold_start" ? actual : topCat)
      : actual;
    if (!chosenCat) {
      Toast.show({ content: "请先点选一个最符合的意图类别" });
      return;
    }
    try {
      const isCorrection = !ok || match.state === "cold_start" || chosenCat !== topCat;
      const s = await sandboxApi.intentSession({
        person_id: personId, transcript: text.trim(), category_id: chosenCat,
        selected_tip_ids: [], selected_case_ids: [], idempotency_key: key("sis"),
      });
      await sandboxApi.intentFeedback({
        person_id: personId, session_id: s.session_id,
        kind: isCorrection ? "intent_correction" : "action_eval",
        ...(isCorrection
          ? { guessed_category: topCat, actual_category: chosenCat }
          : { satisfied: true }),
        observed_text: "练习反馈", confirmed: true, idempotency_key: key("sif"),
      });
      const label = match.intent_candidates.find((c) => c.category_id === chosenCat)?.label ?? chosenCat;
      setDone(isCorrection
        ? `已纠正并教系统记住：这句话在${person ? displayName(person) : "该老人"}这里属于「${label}」（已写入沙箱案例库）`
        : `已确认系统判断正确（「${label}」权重 +1，下次优先推荐）`);
      Toast.show({ content: "练习反馈已记录到沙箱" });
      sandboxApi.intentCases(personId).then((r) => setLibrary(r.items)).catch(() => {});
    } catch (e) { setErr(errText(e)); }
  }

  async function confirmDraft() {
    if (!draft || !readbackOk) return;
    try {
      await sandboxApi.eventConfirm({ draft_id: draft.id, readback_ok: readbackOk });
      setDone("已通过回读核对并保存这条练习记录（仅存沙箱，不污染正式库）");
      Toast.show({ content: "练习记录已保存" });
    } catch (e) { setErr(errText(e)); }
  }

  function reset() {
    setStep(1); setPersonId(""); setMatch(null); setDraft(null);
    setReadbackOk(false); setTakeover(null); setDone(""); setText(""); setActual("");
  }

  const topCandidate = match?.state === "ranked" ? match.intent_candidates[0] : null;

  return (
    <>
      <MobileAppBar title="岗前练手（沙箱）" action={
        <button type="button" className="m2-ab-action" onClick={reset}>重置</button>
      } />
      <div className="m2-sandbox-banner">
        <IconFlask size={18} />
        <span>演练沙箱（虚构老人）· 数据与正式院内库完全隔离</span>
      </div>
      <div className="m2-progress" role="tablist" aria-label="练习进度">
        {[1, 2, 3].map((n) => (
          <button key={n} data-on={step === n} data-done={step > n} onClick={() => { if (n < step) setStep(n as 1 | 2 | 3); }}>
            {n === 1 ? "选练习老人" : n === 2 ? "选情景演练" : "核对与教学"}
          </button>
        ))}
      </div>
      {err && <p className="m2-err" role="alert">{err}</p>}

      {step === 1 && (
        <>
          <div className="m2-card" style={{ marginTop: 10 }}>
            <div className="m2-card-title">新护理员上岗前，在这里练什么？</div>
            <p className="m2-sub">
              正式工作台会写入院内留痕与老人档案。这里提供 3 位虚构练习老人，让你零风险练熟 3 个核心闭环：
              <b>① 识意图并纠正系统</b>、<b>② 关键动作回读防记错</b>、<b>③ 接班速览待办</b>。
            </p>
            {notice && <p className="m2-note">{notice}</p>}
          </div>
          <div className="m2-sandbox-pick">
            {persons.map((p) => (
              <button key={p.id} className="m2-sandbox-card" onClick={() => setPersonId(p.id)}>
                <div className="row" style={{ gap: 10 }}>
                  <ElderAvatar name={displayName(p)} seed={p.id} size={36} />
                  <div>
                    <span className="bed">{p.bed_no} 床</span>
                    <div className="n mt-1">{displayName(p)}</div>
                  </div>
                </div>
                <span className="s mt-1">{p.note || "虚构练习对象"}</span>
              </button>
            ))}
            {persons.length === 0 && <div className="m2-empty2">沙箱还没初始化</div>}
          </div>
        </>
      )}

      {step === 2 && person && (
        <div className="m2-card">
          <div className="m2-card-title">{displayName(person)} · 选一项岗前实训</div>
          <div className="m2-seg" style={{ gridTemplateColumns: "repeat(3,1fr)" }}>
            {KINDS.map((k) => (
              <button key={k.id} data-on={kind === k.id} onClick={() => { setKind(k.id); setText(""); }}>{k.label}</button>
            ))}
          </div>
          {kind !== "takeover" ? (
            <>
              <div className="m2-label">
                {kind === "intent" ? "推荐情景考题（点一下快速填入，也可自由输入）" : "推荐记录练习（含关键动作回读触发测试）"}
              </div>
              <div className="m2-tags">
                {(kind === "intent" ? sc.intent : sc.record).map((item) => (
                  <button key={item} type="button" className="m2-tag" data-on={text === item}
                          onClick={() => setText(item)}>{item}</button>
                ))}
              </div>
              <label className="m2-label" htmlFor="m-sb-text">{kind === "intent" ? "老人说了什么 / 什么表现" : "发生了什么（试试含「药 / 摔 / 吃」）"}</label>
              <textarea id="m-sb-text" className="m2-input" rows={3} maxLength={500} value={text}
                        onChange={(e) => setText(e.target.value)}
                        placeholder={kind === "intent" ? `例如：${sc.intent[0]}` : `例如：${sc.record[0]}`} />
              <button className="m2-primary-btn mt-3" disabled={busy || !text.trim()} onClick={() => void run()}>
                {busy ? "演练中…" : "提交演练并看结果"}
              </button>
            </>
          ) : (
            <>
              <p className="m2-sub mt-3">
                模拟交接班场景：一键查看 {displayName(person)} 的待跟进事项与过往有效做法，练习接班前 30 秒抓重点。
              </p>
              <button className="m2-primary-btn mt-3" disabled={busy} onClick={() => void run()}>查看接手信息</button>
            </>
          )}
        </div>
      )}

      {step === 3 && (
        <>
          {kind === "intent" && match && (
            <div className="m2-card">
              <div className="m2-note" style={{ marginTop: 0, marginBottom: 8 }}>你演练的原话：「{text}」</div>
              {match.state === "safety_hold" ? (
                <div className="m2-alert-card danger mt-0">
                  <div className="t">触发 L1 安全红线拦截 · 演练要点</div>
                  <div>{match.message}</div>
                  <p className="m2-note" style={{ color: "#8c1e2b", marginTop: 8 }}>
                    教学提示：遇到跌倒、胸闷、喘不上气、出血等高危词时，系统会硬拦截常规推荐，务必先原地观察并呼叫现场医护。
                  </p>
                </div>
              ) : match.state === "low_confidence" ? (
                <div className="m2-alert-card warn mt-0"><div className="t">没听清，先不推断</div>{match.message}</div>
              ) : (
                <>
                  {match.state === "cold_start" ? (
                    <div className="m2-alert-card warn mt-0 mb-2">
                      <div className="t">冷启动教学：沙箱里暂无相似历史案例</div>
                      <div>系统不硬猜，也不胡乱塞无关做法。请你先点选下方最符合的意图类别，再点「教系统记住」，下次再说就能精准命中！</div>
                    </div>
                  ) : (
                    <div className="m2-alert-card info mt-0 mb-2">
                      <div className="t">系统匹配倾向：{topCandidate?.label ?? "待确认"}</div>
                      <div>以下做法来自 {person ? displayName(person) : "该老人"} 沙箱中相似的历史案例；如果觉得不对，点选正确类别再点「纠正意图」即可纠偏。</div>
                    </div>
                  )}

                  <div className="m2-label" style={{ marginTop: 6 }}>
                    {match.state === "cold_start" ? "请选择最符合的意图类别" : "判断意图类别（点击可改选纠偏）"}
                  </div>
                  <div className="m2-tags">
                    {match.intent_candidates.map((c) => (
                      <button key={c.category_id} type="button" className="m2-tag" data-on={actual === c.category_id}
                              onClick={() => setActual(c.category_id)}>
                        {c.label}{topCandidate?.category_id === c.category_id ? " · 推荐" : ""}
                      </button>
                    ))}
                  </div>

                  {match.action_candidates.case_actions.length > 0 && (
                    <>
                      <div className="m2-label">命中的相似历史做法</div>
                      {match.action_candidates.case_actions.slice(0, 2).map((a) => (
                        <div key={a.case_id} className="m2-choice-row mt-2">
                          <span className="dot" />
                          <span>
                            <span className="txt">{a.action}</span>
                            <span className="meta">匹配原话：「{a.expression}」 · 上次结果：{a.outcome}</span>
                          </span>
                        </div>
                      ))}
                    </>
                  )}

                  {match.state === "ranked" && match.action_candidates.tips.length > 0 && (
                    <>
                      <div className="m2-label">该老人的通用照护提示</div>
                      {match.action_candidates.tips.slice(0, 2).map((t) => (
                        <div key={t.tip_id} className="m2-choice-row mt-2">
                          <span className="dot" />
                          <span><span className="txt">{t.content}</span></span>
                        </div>
                      ))}
                    </>
                  )}

                  <div className="m2-sheet-actions">
                    {match.state === "cold_start" ? (
                      <button className="m2-primary-btn" disabled={!actual} onClick={() => void sendIntentFeedback(false)}>
                        确认类别并教系统记住
                      </button>
                    ) : (
                      <>
                        <button className="m2-secondary-btn" onClick={() => void sendIntentFeedback(false)}>纠正意图</button>
                        <button className="m2-primary-btn" onClick={() => void sendIntentFeedback(true)}>判断正确</button>
                      </>
                    )}
                  </div>
                </>
              )}
            </div>
          )}

          {kind === "record" && draft && (
            <div className="m2-card">
              <div className="m2-card-title">核对一下（回读硬闸演练）</div>
              <p className="m2-sub">{draft.question}</p>
              <div className="m2-card">{draft.action}</div>
              <label className="check-row my-3">
                <input type="checkbox" checked={readbackOk} onChange={(e) => setReadbackOk(e.target.checked)} />
                我已回读核对，关键信息无误
              </label>
              <button className="m2-primary-btn" disabled={!readbackOk} onClick={() => void confirmDraft()}>保存这条练习记录</button>
            </div>
          )}

          {kind === "takeover" && takeover && (
            <div className="m2-card">
              <div className="m2-card-title">接手时会看到（{person ? displayName(person) : ""}）</div>
              <p className="m2-sub">待跟进 {takeover.open_followups.length} 条 · 已验证做法 {takeover.verified_tips.length + takeover.top_cases.length} 条</p>
              {takeover.top_cases.slice(0, 4).map((c) => (
                <div key={c.case_id} className="m2-list-item">
                  <span className="l"><span className="t">{c.action}</span><span className="s">当时：「{c.expression}」→ {c.outcome}</span></span>
                </div>
              ))}
            </div>
          )}

          {done && <div className="m2-alert-card info">{done}</div>}
          <button className="m2-secondary-btn btn-block mt-3"
                  onClick={() => { setStep(2); setMatch(null); setDraft(null); setTakeover(null); setDone(""); }}>
            换一个情景继续练
          </button>

          <div className="m2-sec">沙箱案例库（{library.length} 条）</div>
          <button className="m2-secondary-btn btn-block mt-2" onClick={() => setLibOpen(!libOpen)}>
            {libOpen ? "收起沙箱案例库" : "查看这位老人的沙箱案例库"}
          </button>
          {libOpen && (
            <div className="m2-card">
              <p className="m2-note">{WEIGHT_NOTE}</p>
              {library.slice(0, 10).map((c) => (
                <div key={c.case_id} className="m2-list-item">
                  <span className="l">
                    <span className="t">{c.expression} → {c.category_label}</span>
                    <span className="s">做法：{c.action} · 权重 {c.weight_real}</span>
                  </span>
                </div>
              ))}
              {library.length === 0 && <div className="m2-empty">还没有案例</div>}
            </div>
          )}
        </>
      )}
      {step === 3 && !match && !draft && !takeover && !err && <div className="m2-empty">正在加载…</div>}
      <button className="m2-secondary-btn" style={{ marginTop: 16 }} onClick={() => router.push("/m/staff")}>回工作台</button>
    </>
  );
}
