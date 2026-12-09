"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ApiError, api, errText } from "../../lib/api";
import { BrandLogo, IconEye, IconEyeOff, IconLock, IconShield, IconWave } from "../../components/Icon";
import { IllustLoginHero } from "../../components/ui/Illustrations";

type Mode = "login" | "register";

const USERNAME_RE = /^[a-zA-Z0-9_-]{2,64}$/;

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState(false);
  const [lockLeft, setLockLeft] = useState(0);
  const [failLeft, setFailLeft] = useState<number | null>(null);
  const tick = useRef<number | null>(null);

  // 锁定倒计时：每秒减 1，归零自动放开按钮。
  useEffect(() => {
    if (lockLeft <= 0) {
      if (tick.current) { window.clearInterval(tick.current); tick.current = null; }
      return;
    }
    if (tick.current) return;
    tick.current = window.setInterval(() => {
      setLockLeft((s) => (s <= 1 ? 0 : s - 1));
    }, 1000);
    return () => {
      if (tick.current) { window.clearInterval(tick.current); tick.current = null; }
    };
  }, [lockLeft]);

  const mmss = (sec: number) =>
    `${Math.floor(sec / 60).toString().padStart(2, "0")}:${(sec % 60).toString().padStart(2, "0")}`;

  async function refreshLock(name: string) {
    try {
      const r = await api.lockStatus(name);
      setLockLeft(r.retry_after_sec);
      setFailLeft(r.failures_left);
    } catch {
      /* 查锁状态失败不影响主流程 */
    }
  }

  async function submit() {
    const name = username.trim();
    if (!name || !password) {
      setErr("用户名和密码都要填");
      return;
    }
    if (lockLeft > 0) return;
    setBusy(true);
    setErr("");
    setOk("");
    try {
      const r = await api.login(name, password);
      router.replace(r.account.role === "admin" ? "/admin" : "/m/staff");
      router.refresh();
    } catch (e) {
      setErr(errText(e));
      const locked = e instanceof ApiError && e.status === 403;
      await refreshLock(name);
      if (locked && lockLeft === 0) setLockLeft(1);
    } finally {
      setBusy(false);
    }
  }

  async function submitRegister() {
    const name = username.trim();
    if (!USERNAME_RE.test(name)) {
      setErr("用户名只能用 2–64 位字母、数字、下划线或连字符；中文名请填「显示名」");
      return;
    }
    if (password.length < 8) {
      setErr("密码至少 8 位");
      return;
    }
    setBusy(true);
    setErr("");
    setOk("");
    try {
      const r = await api.register({ username: name, display_name: displayName.trim(), password });
      setOk(`注册成功：${r.account.display_name}。现在用这个用户名和密码登录。`);
      setMode("login");
      setPassword("");
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  const locked = lockLeft > 0;

  return (
    <main className="login-wrap">
      <div className="login-split">
        <aside className="login-pitch rise">
          <div className="login-brandline">
            <BrandLogo size={42} />
            <span className="login-wordmark">智语</span>
            <span className="login-status-pill">内网私有化 · 语音不出院</span>
          </div>
          <h2 className="login-headline">老人说一句话，<br />护理员马上知道怎么接。</h2>
          <p className="login-lede">结合这位老人的档案、这几天的记录和已验证的做法，给出此刻能做的动作，并写清依据。</p>
          <div className="login-hero-art">
            <IllustLoginHero />
          </div>
          <ol className="login-points">
            <li><span className="n" aria-hidden="true"><IconWave size={18} /></span><span><b>方言说得糙也懂。</b>本机微调方言识别 + 谐音顺句，一句「凉」「想回家」，立刻给出先做什么的顺序。</span></li>
            <li><span className="n teal" aria-hidden="true"><IconShield size={18} /></span><span><b>每条建议有据可查。</b>标出依据哪份档案、哪条已验证做法，护理与复核都心里有底。</span></li>
            <li><span className="n sage" aria-hidden="true"><IconLock size={18} /></span><span><b>隐私留在院里。</b>机构内网本地运行，老人语音与护理记录不出院、不落盘。</span></li>
          </ol>
          <p className="login-foot">安康颐养中心 · 内网部署 · 仅供本机构护理员与管理员使用</p>
        </aside>
        <section className="card login-card login-single rise rise-1">
          <h2>{mode === "login" ? "欢迎回来" : "注册护理员账号"}</h2>
          <p className="login-sub">{mode === "login" ? "输入管理员分配的账号密码；首次登录会引导修改初始密码。" : "自助注册默认为护理员角色，注册完成后返回登录页即可进入。"}</p>

          <div className="seg-tabs" role="tablist" aria-label="登录或注册">
            <button type="button" role="tab" aria-selected={mode === "login"} className="seg-tab"
                    data-on={mode === "login"}
                    onClick={() => { setMode("login"); setErr(""); }}>登录</button>
            <button type="button" role="tab" aria-selected={mode === "register"} className="seg-tab"
                    data-on={mode === "register"}
                    onClick={() => { setMode("register"); setErr(""); setOk(""); }}>注册新账号</button>
          </div>

          <label className="label" htmlFor="username">用户名</label>
          <input id="username" className="input" value={username} autoComplete="username"
                 placeholder={mode === "register" ? "字母数字，如 liuhuli" : "管理员发给你的账号"}
                 onChange={(e) => setUsername(e.target.value)} />

          {mode === "register" && (
            <>
              <label className="label" htmlFor="display_name">显示名（别人看到的名字）</label>
              <input id="display_name" className="input" value={displayName} placeholder="如：刘护理"
                     onChange={(e) => setDisplayName(e.target.value)} />
            </>
          )}

          <label className="label" htmlFor="password">密码</label>
          <div className="pw-wrap">
            <input id="password" className="input" type={showPw ? "text" : "password"} value={password}
                   autoComplete={mode === "register" ? "new-password" : "current-password"}
                   placeholder={mode === "register" ? "至少 8 位" : "输入密码"}
                   onChange={(e) => setPassword(e.target.value)}
                   onKeyDown={(e) => { if (e.key === "Enter") void (mode === "login" ? submit() : submitRegister()); }} />
            <button type="button" className="pw-toggle" aria-label={showPw ? "隐藏密码" : "显示密码"}
                    onClick={() => setShowPw((v) => !v)}>
              {showPw ? <IconEyeOff size={18} /> : <IconEye size={18} />}
            </button>
          </div>

          <button className="btn btn-main btn-block" style={{ marginTop: 20 }} disabled={busy || (mode === "login" && locked)}
                  onClick={() => void (mode === "login" ? submit() : submitRegister())}>
            {busy ? "处理中…" : mode === "login" ? (locked ? `锁定中 ${mmss(lockLeft)}` : "登录") : "注册"}
          </button>

          {locked && (
            <p className="err-line" role="alert" style={{ marginTop: 12, marginBottom: 0 }}>
              密码连错 5 次，账号锁定 15 分钟。剩余 <b>{mmss(lockLeft)}</b>，倒计时结束自动可再试。
            </p>
          )}
          {err && !locked && <p className="err-line" role="alert" style={{ marginTop: 12, marginBottom: 0 }}>{err}</p>}
          {ok && <p className="ok-line" role="status" style={{ marginTop: 12, marginBottom: 0 }}>{ok}</p>}
          {failLeft != null && failLeft < 5 && failLeft > 0 && !locked && (
            <p className="muted" style={{ fontSize: 12, marginTop: 8, marginBottom: 0 }}>
              还可以再错 {failLeft} 次；连错 5 次会锁 15 分钟。
            </p>
          )}
          <div className="login-sep" />
          <p className="muted" style={{ fontSize: 12, margin: 0 }}>
            登录态采用 RS256 双令牌保护；管理员建的账号首次登录须修改初始密码。
          </p>
        </section>
      </div>
    </main>
  );
}
