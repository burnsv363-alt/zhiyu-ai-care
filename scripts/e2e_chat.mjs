import { chromium } from "playwright";

const BASE = "http://127.0.0.1:3000";
const API = "http://127.0.0.1:8000";

async function login() {
  const res = await fetch(API + "/api/auth/login", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ username: "huli", password: "zhiyu-dev-2026" }),
  });
  if (!res.ok) throw new Error("login " + res.status);
  return res.headers.getSetCookie().map((s) => {
    const [pair] = s.split(";");
    const eq = pair.indexOf("=");
    return { name: pair.slice(0, eq), value: pair.slice(eq + 1), domain: "127.0.0.1", path: "/" };
  });
}

const browser = await chromium.launch({ channel: "msedge" });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, ignoreHTTPSErrors: true });
const cookies = await login();
await ctx.addCookies(cookies);
const page = await ctx.newPage();
page.on("console", (m) => { if (m.type() === "error") console.log("[console]", m.text().slice(0, 160)); });

await page.goto(BASE + "/m/staff", { waitUntil: "domcontentloaded" });
await page.waitForSelector(".m2-composer textarea", { timeout: 30000 });
await page.fill(".m2-composer textarea", "他从床上摔下来了");
await page.click(".m2-composer .m2-send");
await page.waitForSelector(".m2-turn-ai", { timeout: 45000 });
await page.waitForSelector(".m2-turn-ai .m2-reply", { timeout: 90000 });
await page.waitForTimeout(400);
const text = await page.locator(".m2-turn-ai").last().innerText();
const cls = await page.locator(".m2-turn-ai").last().getAttribute("class");
await page.screenshot({ path: "docs/_ui/probe-chat.png" });
console.log("class:", cls);
console.log("--- card ---\n" + text);
await browser.close();
