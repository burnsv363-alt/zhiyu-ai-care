#!/usr/bin/env node
// 多视口整页截图：用本机 Edge（channel: msedge），不下载浏览器。
// 用法：node scripts/shots.mjs   （需 web:3000 与 api:8000 在跑）
import { chromium } from "playwright";
import fs from "node:fs/promises";
import path from "node:path";

const BASE = process.env.SHOT_BASE || "http://127.0.0.1:3000";
const API = process.env.API_BASE || "http://127.0.0.1:8000";
const OUT = process.env.SHOT_OUT || "docs/_ui/shots";

const VPS = {
  phone: { width: 390, height: 844, dsf: 3 },
  tablet: { width: 768, height: 1024, dsf: 2 },
  desktop: { width: 1440, height: 900, dsf: 1 },
};

const PAGES = [
  { path: "/login", name: "login", who: null, vps: ["desktop", "phone"] },
  { path: "/m/staff", name: "staff", who: "staff", vps: ["phone", "tablet", "desktop"] },
  { path: "/m/record", name: "record", who: "staff", vps: ["phone", "desktop"] },
  { path: "/m/qa", name: "qa", who: "staff", vps: ["phone", "desktop"] },
  { path: "/m/sandbox", name: "sandbox", who: "staff", vps: ["phone", "desktop"] },
  { path: "/m/takeover", name: "takeover", who: "staff", vps: ["phone", "desktop"] },
  { path: "/admin", name: "admin", who: "admin", vps: ["desktop", "tablet"] },
];

async function login(username, password) {
  const res = await fetch(API + "/api/auth/login", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new Error("login " + username + " -> " + res.status);
  const all = typeof res.headers.getSetCookie === "function" ? res.headers.getSetCookie() : [];
  const hit = all.map((s) => s.split(";")[0]).find((s) => s.startsWith("zhiyu_session="));
  if (!hit) throw new Error("no zhiyu_session cookie for " + username);
  return hit.slice("zhiyu_session=".length);
}

async function contextFor(browser, who) {
  // dev 走 --https 时证书是自签的，截图脚本要放行，否则一张都拍不出来。
  const ctx = await browser.newContext({ viewport: VPS.desktop, deviceScaleFactor: 1, ignoreHTTPSErrors: true });
  if (who) {
    const token = await login(who === "admin" ? "admin" : "huli", "zhiyu-dev-2026");
    await ctx.addCookies([
      { name: "zhiyu_session", value: token, domain: "127.0.0.1", path: "/" },
      { name: "zhiyu_session", value: token, domain: "localhost", path: "/" },
    ]);
  }
  return ctx;
}

const main = async () => {
  await fs.mkdir(OUT, { recursive: true });
  const browser = await chromium.launch({ channel: "msedge" });
  const ctxs = { anon: await contextFor(browser, null), staff: await contextFor(browser, "staff"), admin: await contextFor(browser, "admin") };
  const made = [];
  for (const p of PAGES) {
    const ctx = ctxs[p.who ?? "anon"];
    for (const vp of p.vps) {
      const page = await ctx.newPage();
      await page.setViewportSize({ width: VPS[vp].width, height: VPS[vp].height });
      const url = BASE + p.path;
      await page.goto(url, { waitUntil: "domcontentloaded", timeout: 45000 });
      try {
        await page.waitForLoadState("networkidle", { timeout: 12000 });
      } catch {}
      await page.waitForTimeout(600);
      const file = path.join(OUT, vp + "-" + p.name + ".png");
      await page.screenshot({ path: file, fullPage: true });
      made.push(file + "  " + url);
      await page.close();
    }
  }
  await browser.close();
  console.log(made.join("\n"));
  console.log("total " + made.length);
};

main().catch((e) => {
  console.error("FAILED", e.message);
  process.exit(1);
});
