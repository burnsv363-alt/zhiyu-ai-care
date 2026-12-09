"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, errText, isUnauthorized, type Account, type Person } from "../../../lib/api";
import TipReview from "../../../components/TipReview";
import ConsentAdmin from "../../../components/ConsentAdmin";
import UsageAdmin from "../../../components/UsageAdmin";
import KbAdmin from "../../../components/KbAdmin";
import AccountAdmin from "../../../components/admin/AccountAdmin";
import PersonAdmin from "../../../components/admin/PersonAdmin";
import ArchiveAdmin from "../../../components/admin/ArchiveAdmin";
import AuditAdmin from "../../../components/admin/AuditAdmin";
import AdminAssistant from "../../../components/admin/AdminAssistant";
import AdminQa from "../../../components/admin/AdminQa";
import TraceAdmin from "../../../components/admin/TraceAdmin";
import {
  IconUsers, IconFolder, IconBadge, IconScroll, IconLock, IconShield, IconSpark, IconSprout, IconChat, IconFlask, IconWave,
} from "../../../components/Icon";
import { Skeleton, ToastBar } from "../../../components/ui";
import { IllustWelcomeWave } from "../../../components/ui/Illustrations";

type Tab = "accounts" | "persons" | "qa" | "tips" | "consent" | "kb" | "usage" | "trace" | "audit";
const VALID_TABS: readonly Tab[] = ["accounts", "persons", "qa", "tips", "consent", "kb", "usage", "trace", "audit"];

const NAV: Array<{ name: string; items: Array<{ id: Tab; label: string; icon: React.ReactNode }> }> = [
  {
    name: "账号与档案",
    items: [
      { id: "accounts", label: "账号", icon: <IconUsers size={17} /> },
      { id: "persons", label: "档案", icon: <IconFolder size={17} /> },
    ],
  },
  {
    name: "内容与知识",
    items: [
      { id: "qa", label: "智能问答", icon: <IconChat size={17} /> },
      { id: "tips", label: "提示复核", icon: <IconBadge size={17} /> },
      { id: "kb", label: "知识库", icon: <IconSprout size={17} /> },
    ],
  },
  {
    name: "治理与留痕",
    items: [
      { id: "consent", label: "授权与模型", icon: <IconShield size={17} /> },
      { id: "usage", label: "使用概览", icon: <IconSpark size={17} /> },
      { id: "trace", label: "调用链", icon: <IconFlask size={17} /> },
      { id: "audit", label: "留痕", icon: <IconScroll size={17} /> },
    ],
  },
];

export default function AdminPage() {
  const router = useRouter();
  const [me, setMe] = useState<Account | null>(null);
  const [denied, setDenied] = useState(false);
  const [tab, setTab] = useState<Tab>("accounts");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  const [accounts, setAccounts] = useState<Account[]>([]);
  const [persons, setPersons] = useState<Person[]>([]);
  const [pendingN, setPendingN] = useState(0);
  const [voiceOk, setVoiceOk] = useState<boolean | null>(null);
  const [voiceLabel, setVoiceLabel] = useState("");
  const [editFor, setEditFor] = useState<Person | null>(null);
  const [creating, setCreating] = useState(false);

  const [pwCurrent, setPwCurrent] = useState("");
  const [pwNew, setPwNew] = useState("");
  const [pwErr, setPwErr] = useState("");

  // 从 URL 读取 ?tab=...，刷新页面不丢失当前页签
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("tab");
    if (q && (VALID_TABS as readonly string[]).includes(q)) {
      setTab(q as Tab);
    }
  }, []);

  const reload = useCallback(async () => {
    const [a, p] = await Promise.all([api.accounts(), api.persons()]);
    setAccounts(a.accounts);
    setPersons(p.persons);
    api.tipsPending().then((r) => setPendingN(r.count)).catch(() => setPendingN(0));
    api.voiceStatus()
      .then((v) => {
        setVoiceOk(v.available);
        setVoiceLabel(v.engine ? `${v.engine}` : "本机引擎");
      })
      .catch(() => setVoiceOk(false));
  }, []);

  useEffect(() => {
    let alive = true;
    api.me()
      .then(async (r) => {
        if (!alive) return;
        if (r.account.role !== "admin") { setDenied(true); return; }
        setMe(r.account);
        await reload();
      })
      .catch((e) => {
        if (!alive) return;
        if (isUnauthorized(e)) { router.replace("/login"); return; }
        setErr(errText(e));
      });
    return () => { alive = false; };
  }, [router, reload]);

  /** 子组件干完活后的统一出口：清错误 → 显示一句话 → 重新拉列表。 */
  const done = useCallback((m: string) => {
    setErr("");
    setMsg(m);
    void reload();
  }, [reload]);

  function switchTab(t: Tab) {
    setTab(t);
    setErr("");
    setMsg("");
    setEditFor(null);
    setCreating(false);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.set("tab", t);
      window.history.replaceState(null, "", url.toString());
    }
  }

  if (denied) {
    return (
      <main className="shell">
        <h1>管理</h1>
        <div className="empty"><span className="empty-mark ib-sky"><IconLock size={24} /></span>这里需要管理员账号。请联系机构管理员。</div>
      </main>
    );
  }

  if (me?.must_change_password === 1) {
    return (
      <main className="shell">
        <div className="card rise" data-zone="review" style={{ maxWidth: 520, margin: "40px auto" }}>
          <div className="k">首次登录 · 修改初始密码</div>
          <p className="muted">初始密码（含开发缺省口令）必须本人改掉后才能使用管理台。</p>
          <label className="label" htmlFor="adm-pw-cur" style={{ marginTop: 0 }}>当前（初始）密码</label>
          <input id="adm-pw-cur" type="password" className="input" value={pwCurrent} onChange={(e) => setPwCurrent(e.target.value)} />
          <label className="label" htmlFor="adm-pw-new">新密码（≥8位，别用用户名/常见弱口令）</label>
          <input id="adm-pw-new" type="password" className="input" value={pwNew} onChange={(e) => setPwNew(e.target.value)} />
          {pwErr && <p className="err-line" role="alert">{pwErr}</p>}
          <button className="btn btn-main btn-block" style={{ marginTop: 14 }}
                  disabled={!pwCurrent || !pwNew}
                  onClick={() => void (async () => {
                    setPwErr("");
                    try {
                      await api.changePassword(pwCurrent, pwNew);
                      const r = await api.me();
                      setMe(r.account);
                      await reload();
                    } catch (e) { setPwErr(errText(e)); }
                  })()}>修改并进入管理台</button>
        </div>
      </main>
    );
  }

  return (
    <main className="shell admin-wide">
      <ToastBar message={err || msg} tone={err ? "err" : "ok"} onClose={() => { setErr(""); setMsg(""); }} />
      <div className="adm-hero rise">
        <IllustWelcomeWave className="adm-hero-wave" />
        <div className="adm-hero-text">
          <div className="adm-hero-kicker">安康颐养中心 · 内网私有化运行</div>
          <h1>机构的管理台</h1>
          <p>
            {me ? `${me.display_name} · ` : ""}账号、档案、知识库复核与全链路操作留痕，每一步均可追溯。
          </p>
        </div>
        <div className="adm-hero-pills">
          <button type="button" className="adm-stat-pill" style={{ cursor: "pointer" }} onClick={() => switchTab("persons")}>
            <span className="adm-stat-ic" aria-hidden="true"><IconUsers size={17} /></span>
            <span className="adm-stat-col">
              <span>在院老人</span>
              <b>{persons.length}</b>
            </span>
          </button>
          <button type="button" className={`adm-stat-pill${pendingN > 0 ? " warn" : ""}`} style={{ cursor: "pointer" }}
                  onClick={() => switchTab("tips")}>
            <span className="adm-stat-ic" aria-hidden="true"><IconBadge size={17} /></span>
            <span className="adm-stat-col">
              <span>待复核提示</span>
              <b>{pendingN}</b>
            </span>
          </button>
          {voiceOk !== null && (
            <span className={`adm-stat-pill${voiceOk ? " ok" : ""}`}>
              <span className="adm-stat-ic" aria-hidden="true"><IconWave size={17} /></span>
              <span className="adm-stat-col">
                <span>本机语音引擎</span>
                <b>{voiceOk ? `就绪 · ${voiceLabel}` : "离线"}</b>
              </span>
            </span>
          )}
        </div>
      </div>
      <div className="admin-grid rise rise-1">
        <nav className="admin-nav" aria-label="管理功能区">
          {NAV.map((g) => (
            <div key={g.name} className="admin-nav-group">
              <div className="admin-nav-label">{g.name}</div>
              {g.items.map((it) => (
                <button key={it.id} className="admin-nav-item" data-on={tab === it.id}
                        onClick={() => switchTab(it.id)}>
                  {it.icon}
                  <span>{it.label}</span>
                  {it.id === "tips" && pendingN > 0 && <span className="nav-badge">{pendingN}</span>}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="admin-col">
          {!me && !err && <Skeleton card lines={5} />}
          {me && (
            <>
              {tab === "accounts" && <AccountAdmin accounts={accounts} me={me} onChanged={done} />}

              {tab === "persons" && (
                <section className="rise rise-2">
                  {!creating && !editFor && (
                    <ArchiveAdmin persons={persons} accounts={accounts}
                                  onEdit={(p) => { setEditFor(p); setCreating(false); }}
                                  onCreate={() => setCreating(true)}
                                  onGotoAccounts={() => switchTab("accounts")} />
                  )}

                  {creating && (
                    <PersonAdmin
                      onDone={(m) => { done(m); setCreating(false); }}
                      onCancel={() => setCreating(false)}
                    />
                  )}

                  {editFor && (
                    <PersonAdmin
                      key={editFor.id}
                      person={editFor}
                      onDone={(m) => { done(m); setEditFor(null); }}
                      onCancel={() => setEditFor(null)}
                    />
                  )}
                </section>
              )}

              {tab === "qa" && <AdminQa />}
              {tab === "tips" && <TipReview persons={persons} />}
              {tab === "consent" && <ConsentAdmin persons={persons} />}
              {tab === "kb" && <KbAdmin persons={persons} />}
              {tab === "usage" && <UsageAdmin />}
              {tab === "trace" && <TraceAdmin />}
              {tab === "audit" && <AuditAdmin />}
            </>
          )}
        </div>
      </div>
      <AdminAssistant onGo={switchTab} />
    </main>
  );
}
