// 硬性要求：应用与契约源码里不许出现 any（S1 验收门 ⑤）。
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

// 默认扫仓库；允许传路径，好让负向测试在临时目录里验「真能拦住」
const ROOTS = process.argv.slice(2).length ? process.argv.slice(2) : ["apps/web", "packages/shared/src"];
const SKIP = new Set(["node_modules", ".next", ".next-e2e", "dist"]);
const PATTERN = /(:\s*any\b)|(\bas\s+any\b)|(<any>)/;
const hits = [];

function walk(dir) {
  for (const name of readdirSync(dir)) {
    if (SKIP.has(name)) continue;
    const p = join(dir, name);
    const st = statSync(p);
    if (st.isDirectory()) walk(p);
    else if (/\.(ts|tsx)$/.test(name)) {
      const lines = readFileSync(p, "utf8").split("\n");
      lines.forEach((line, i) => {
        if (PATTERN.test(line)) hits.push(p + ":" + (i + 1) + "  " + line.trim());
      });
    }
  }
}

for (const r of ROOTS) {
  try { walk(r); } catch (e) { console.log("skip " + r + ": " + e.message); }
}

if (hits.length) {
  console.error("发现 any：");
  for (const h of hits) console.error("  " + h);
  process.exit(1);
}
console.log("no-any ok: 0 处 any");
