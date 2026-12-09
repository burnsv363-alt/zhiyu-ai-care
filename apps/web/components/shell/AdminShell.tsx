"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Account } from "../../lib/api";
import { BrandLogo } from "../Icon";
import { ElderAvatar } from "../ui";

/** 网页端壳：只有管理台。护理员工作台只存在于手机端（/m/*）。 */
export default function AdminShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [account, setAccount] = useState<Account | null>(null);

  useEffect(() => {
    api.me().then((r) => setAccount(r.account)).catch(() => setAccount(null));
  }, []);

  async function logout() {
    try { await api.logout(); } catch { /* 会话可能已失效 */ }
    router.replace("/login");
  }

  return (
    <div className="adm-shell">
      <header className="adm-topbar">
        <Link className="brand" href="/admin">
          <BrandLogo size={34} />
          <span>智语</span>
          <span className="brand-sub">机构管理台</span>
        </Link>
        <div className="row" style={{ gap: 10 }}>
          {account && (
            <span className="adm-user-pill">
              <ElderAvatar name={account.display_name} seed={account.username} size={22} />
              <span>{account.display_name === "管理员" ? "管理员" : `${account.display_name}（管理员）`}</span>
            </span>
          )}
          <button className="btn btn-ghost btn-sm" onClick={() => void logout()}>退出</button>
        </div>
      </header>
      <main className="adm-main">{children}</main>
    </div>
  );
}
