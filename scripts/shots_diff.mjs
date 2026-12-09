#!/usr/bin/env node
// 视觉回归：把两次 scripts/shots.mjs 的输出逐像素对比。
// 用法：node scripts/shots_diff.mjs --a docs/_ui/shots-base --b docs/_ui/shots
import fs from "node:fs/promises";
import path from "node:path";
import { PNG } from "pngjs";
import pixelmatch from "pixelmatch";

const arg = (name, dflt) => {
  const i = process.argv.indexOf("--" + name);
  return i > -1 && process.argv[i + 1] ? process.argv[i + 1] : dflt;
};
const A = arg("a", "docs/_ui/shots-base");
const B = arg("b", "docs/_ui/shots");
const OUT = arg("out", "docs/_ui/shots-diff");
const STRICT = process.argv.includes("--strict");

const readPng = async (p) => PNG.sync.read(await fs.readFile(p));
const main = async () => {
  await fs.mkdir(OUT, { recursive: true });
  let names = [];
  try {
    names = (await fs.readdir(A)).filter((f) => f.endsWith(".png")).sort();
  } catch {
    console.error("没有基线目录 " + A + "（先跑 node scripts/shots.mjs 并把它当基线）");
    process.exit(2);
  }
  const rows = [];
  for (const name of names) {
    const pb = path.join(B, name);
    let imgB;
    try {
      imgB = await readPng(pb);
    } catch {
      rows.push({ name, status: "缺少新图", ratio: 1 });
      continue;
    }
    const imgA = await readPng(path.join(A, name));
    if (imgA.width !== imgB.width || imgA.height !== imgB.height) {
      rows.push({ name, status: "尺寸变了 " + imgA.width + "x" + imgA.height + " → " + imgB.width + "x" + imgB.height, ratio: 1 });
      continue;
    }
    const out = new PNG({ width: imgA.width, height: imgA.height });
    const n = pixelmatch(imgA.data, imgB.data, out.data, imgA.width, imgA.height, { threshold: 0.1 });
    const ratio = n / (imgA.width * imgA.height);
    if (n > 0) await fs.writeFile(path.join(OUT, "diff-" + name), PNG.sync.write(out));
    rows.push({ name, status: n === 0 ? "一致" : "变了", ratio });
  }
  const pad = (s, n) => String(s).padEnd(n, " ");
  console.log(pad("截图", 26) + pad("结果", 30) + "差异");
  for (const r of rows) console.log(pad(r.name, 26) + pad(r.status, 30) + (r.ratio * 100).toFixed(2) + "%");
  const bad = rows.filter((r) => r.ratio > 0.0005);
  console.log("\n变了 " + bad.length + " / " + rows.length + " 张；差异图在 " + OUT);
  if (STRICT && bad.length) process.exit(1);
};
main().catch((e) => {
  console.error("FAILED", e.message);
  process.exit(1);
});
