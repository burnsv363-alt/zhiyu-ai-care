"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Account } from "../lib/api";
import { BrandLogo } from "./Icon";

export default function TopBar() {
  const path = usePathname();
  const router = useRouter();
  const [account, setAccount] = useState<Account | null>(null);

  useEffect(() => {
    let alive = true;
    api.me().then((r) => { if (alive) setAccount(r.account); }).catch(() => { if (alive) setAccount(null); });
    return () => { alive = false; };
  }, [path]);

  if (path === "/login" || path.startsWith("/m/")) return null;

  const nav = [
    { href: "/staff", label: "工作台" },
    ...(account?.role === "admin" ? [{ href: "/admin", label: "管理" }] : []),
    { href: "/sandbox", label: "练习" },
  ];

  async function logout() {
    try { await api.logout(); } catch { /* 会话可能已失效 */ }
    setAccount(null);
    router.replace("/login");
    router.refresh();
  }

  return (
    <header className="topbar">
      <Link className="brand" href="/">
        <BrandLogo size={34} />
        <span>智语<span className="brand-sub">护理好帮手</span></span>
      </Link>
      <nav className="nav">
        {nav.map((n) => (
          <Link key={n.href} href={n.href} data-active={path === n.href}>
            {n.label}
          </Link>
        ))}
      </nav>
      <div className="user-chip">
        {account ? (
          <>
            <span className="user-name">{account.display_name}</span>
            <button className="btn btn-ghost" style={{ minHeight: 38, padding: "6px 14px", fontSize: 13 }}
                    onClick={() => void logout()}>退出</button>
          </>
        ) : (
          <Link className="btn btn-ghost" style={{ minHeight: 38, padding: "6px 14px", fontSize: 13 }} href="/login">登录</Link>
        )}
      </div>
    </header>
  );
}