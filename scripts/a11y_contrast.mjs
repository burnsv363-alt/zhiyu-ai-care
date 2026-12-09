#!/usr/bin/env node
// 对比度审计：解析 CSS 里的 token，按实际会出现的配对算 WCAG 2.x 对比度。
// 用法：node scripts/a11y_contrast.mjs [--strict]
import fs from "node:fs/promises";
import path from "node:path";

const FILES = ["apps/web/app/globals.css", "apps/web/app/mobile2.css", "apps/web/app/assistant.css"];
const STRICT = process.argv.includes("--strict");

const hex2rgb = (hex) => {
  let h = hex.replace("#", "").trim();
  if (h.length === 3) h = h.split("").map((c) => c + c).join("");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
};
const lin = (c) => {
  const s = c / 255;
  return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
};
const lum = (rgb) => 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2]);
const ratio = (a, b) => {
  const la = lum(hex2rgb(a));
  const lb = lum(hex2rgb(b));
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
};

const loadTokens = async () => {
  const tokens = new Map();
  for (const rel of FILES) {
    let css = "";
    try {
      css = await fs.readFile(path.join(process.cwd(), rel), "utf8");
    } catch {
      continue;
    }
    const re = /(--[a-z0-9-]+)\s*:\s*([^;]+);/gi;
    let m;
    while ((m = re.exec(css))) {
      const name = m[1];
      const value = m[2].trim();
      if (!tokens.has(name)) tokens.set(name, value);
    }
  }
  const resolve = (name, depth) => {
    if (depth > 6) return null;
    const raw = tokens.get(name);
    if (!raw) return null;
    const ref = raw.match(/^var\((--[a-z0-9-]+)\)$/i);
    if (ref) return resolve(ref[1], depth + 1);
    const hex = raw.match(/#[0-9a-f]{3,8}/i);
    return hex ? hex[0] : null;
  };
  return { tokens, resolve };
};

// [前景, 背景, 用途, 最小对比度]
const PAIRS = [
  ["--ink", "--bg", "正文 / 页面底", 4.5],
  ["--ink-soft", "--bg", "次要正文 / 页面底", 4.5],
  ["--muted", "--bg", "辅助说明 / 页面底", 4.5],
  ["--ink", "--surface", "正文 / 卡片", 4.5],
  ["--ink-soft", "--surface", "次要正文 / 卡片", 4.5],
  ["--muted", "--surface", "辅助说明 / 卡片", 4.5],
  ["--brand", "--surface", "主色文字·链接 / 卡片", 4.5],
  ["--brand", "--brand-soft", "主色文字 / 主色浅底", 4.5],
  ["--surface", "--brand", "按钮白字 / 主色底", 4.5],
  ["--surface", "--brand-deep", "按钮白字 / 主色深底", 4.5],
  ["--m-ink", "--m-bg", "移动端正文 / 底", 4.5],
  ["--m-sub", "--m-bg", "移动端辅助 / 底", 4.5],
  ["--m-sub", "--m-card", "移动端辅助 / 卡片", 4.5],
  ["--m-primary", "--m-card", "移动端主色文字 / 卡片", 4.5],
  ["--m-card", "--m-primary", "移动端按钮白字 / 主色底", 4.5],
  ["--m-danger", "--m-danger-soft", "警示文字 / 警示底", 4.5],
  ["--m-amber", "--m-amber-soft", "提醒文字 / 提醒底", 4.5],
  ["--line", "--bg", "描边 / 页面底（非文字，≥1.5 即可）", 1.5],
  ["--line", "--surface", "描边 / 卡片（非文字，≥1.5 即可）", 1.5],
];

const main = async () => {
  const { resolve } = await loadTokens();
  const rows = [];
  for (const [fg, bg, use, min] of PAIRS) {
    const f = resolve(fg, 0);
    const b = resolve(bg, 0);
    if (!f || !b) {
      rows.push({ use, fg, bg, r: null, min, note: "缺 token" });
      continue;
    }
    const r = ratio(f, b);
    rows.push({ use, fg: f, bg: b, r, min, note: r >= min ? "过" : "不足" });
  }
  const pad = (s, n) => String(s).padEnd(n, " ");
  console.log(pad("用途", 34) + pad("前景", 10) + pad("背景", 10) + pad("对比度", 9) + "要求");
  for (const row of rows) {
    console.log(
      pad(row.use, 34) + pad(row.fg, 10) + pad(row.bg, 10) + pad(row.r === null ? "—" : row.r.toFixed(2), 9) + "≥" + row.min + " " + row.note
    );
  }
  const bad = rows.filter((r) => r.r !== null && r.r < r.min);
  console.log("\n不足 " + bad.length + " / " + rows.length + " 项");
  if (STRICT && bad.length) process.exit(1);
};
main().catch((e) => {
  console.error("FAILED", e.message);
  process.exit(1);
});
