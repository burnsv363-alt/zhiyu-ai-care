"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { TabBar } from "antd-mobile";
import { api, errText, isUnauthorized, type Account } from "../../lib/api";
import { PersonProvider } from "../../lib/PersonContext";
import { IconChat, IconPen, IconScroll } from "../Icon";
import { Skeleton } from "../ui";

const TABS = [
  { key: "/m/staff", title: "工作台", icon: <IconChat size={22} /> },
  { key: "/m/record", title: "记一笔", icon: <IconPen size={22} /> },
  { key: "/m/qa", title: "问答", icon: <IconScroll size={22} /> },
];

/** 移动端壳：antd-mobile TabBar 三 Tab；首登强制改密在此拦截。 */
export default function MobileShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [me, setMe] = useState<Account | null>(null);
  const [ready, setReady] = useState(false);
  const [pwCur, setPwCur] = useState("");
  const [pwNew, setPwNew] = useState("");
  const [pwErr, setPwErr] = useState("");
  const [pwBusy, setPwBusy] = useState(false);

  useEffect(() => {
    document.body.classList.add("m-mode");
    return () => document.body.classList.remove("m-mode");
  }, []);

  useEffect(() => {
    let alive = true;
    api.me()
      .then((r) => { if (alive) { setMe(r.account); setReady(true); } })
      .catch((e) => {
        if (!alive) return;
        if (isUnauthorized(e)) router.replace("/login");
        else setReady(true);
      });
    return () => { alive = false; };
  }, [router]);

  const active = TABS.find((t) => path.startsWith(t.key))?.key ?? "/m/staff";

  if (me?.must_change_password === 1) {
    return (
      <div className="m2 m2-shell" style={{ padding: "32px 20px" }}>
        <div className="m2-card">
          <div className="m2-h1" style={{ fontSize: 22 }}>先改掉初始密码</div>
          <p className="m2-sub">管理员给你的初始密码只有你知道才算数，改完才能使用工作台。</p>
          <label className="m2-label" htmlFor="m-pw-cur">当前（初始）密码</label>
          <input id="m-pw-cur" className="m2-input" type="password" value={pwCur} onChange={(e) => setPwCur(e.target.value)} />
          <label className="m2-label" htmlFor="m-pw-new">新密码（≥8位）</label>
          <input id="m-pw-new" className="m2-input" type="password" value={pwNew} onChange={(e) => setPwNew(e.target.value)} />
          {pwErr && <p className="m2-err" role="alert">{pwErr}</p>}
          <button className="m2-primary-btn" disabled={!pwCur || !pwNew || pwBusy} style={{ marginTop: 16 }}
                  onClick={() => void (async () => {
                    setPwBusy(true); setPwErr("");
                    try {
                      await api.changePassword(pwCur, pwNew);
                      const r = await api.me();
                      setMe(r.account);
                    } catch (e) { setPwErr(errText(e)); }
                    finally { setPwBusy(false); }
                  })()}>
            {pwBusy ? "正在修改…" : "修改并进入工作台"}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="m2 m2-shell">
      <div className="m2-content">
        <PersonProvider>
          {ready ? children : (
            <div className="m2-skel-wrap">
              <Skeleton card lines={3} />
              <Skeleton card lines={4} />
            </div>
          )}
        </PersonProvider>
      </div>
      <div className="m2-tabbar">
        <TabBar activeKey={active} onChange={(k) => router.push(k)}>
          {TABS.map((t) => (
            <TabBar.Item key={t.key} icon={t.icon} title={t.title} />
          ))}
        </TabBar>
      </div>
    </div>
  );
}