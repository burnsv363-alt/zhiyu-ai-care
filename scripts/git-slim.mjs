#!/usr/bin/env node
// 一次性瘦身：把 727MB 的 .git 压到可推 GitHub 的体积。
// 用法：
//   node scripts/git-slim.mjs          # 预演，只打印将要做什么
//   node scripts/git-slim.mjs --run    # 真执行（自动备份 .git）
import { execFileSync } from "node:child_process"
import { cpSync, existsSync, mkdirSync, writeFileSync } from "node:fs"
import { join, resolve } from "node:path"

const ROOT = resolve(import.meta.dirname, "..")
const RUN = process.argv.includes("--run")
const HB = "=".repeat(52)

function git(args, { quiet = true } = {}) {
  return execFileSync("git", args, {
    cwd: ROOT,
    encoding: "utf8",
    stdio: quiet ? ["ignore", "pipe", "pipe"] : "inherit",
  })
}
const log = (...a) => console.log(...a)
const heading = (t) => { log(""); log(HB); log(t); log(HB) }

heading("1. 现状")
try { log(git(["count-objects", "-vH"]).trim()) } catch { log("（读不到仓库信息）") }
let branch = "main"
try { branch = git(["branch", "--show-current"]).trim() || "main" } catch {}
log("当前分支:", branch)
log("未提交改动:", git(["status", "--porcelain"]).split("\n").filter(Boolean).length, "项")

heading("2. 要摘掉的东西")
log("  models/hf/**          历史里约 671MB（small 461 + base 138 + tiny 72）")
log("  temp/cu12/cublas.whl  约 53.6MB")
log("GitHub 硬限：单文件 100MB 直接拒收（GH001: Large files detected）")

if (!RUN) {
  heading("预演结束")
  log("确认无误后执行： node scripts/git-slim.mjs --run")
  log("它会：备份 .git -> 摘索引 -> 压成单个 commit -> gc")
  process.exit(0)
}

heading("3. 备份 .git")
const ts = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19)
const bak = join(resolve(ROOT, ".."), "zhiyu-git-backup-" + ts)
if (existsSync(bak)) throw new Error("备份目录已存在: " + bak)
mkdirSync(bak, { recursive: true })
const t0 = Date.now()
cpSync(join(ROOT, ".git"), join(bak, ".git"), { recursive: true })
log("已备份到", bak, "用时", ((Date.now() - t0) / 1000).toFixed(1) + "s")

heading("4. 记录旧历史")
const history = git(["log", "--oneline", "--all"])
writeFileSync(join(ROOT, "docs", "_git-history-before-slim.txt"), history, "utf8")
log(history.split("\n").filter(Boolean).length, "条 commit -> docs/_git-history-before-slim.txt")

heading("5. 从索引摘掉大文件（磁盘文件保留）")
for (const p of ["models/hf", "temp/cu12", "temp"]) {
  try { git(["rm", "-r", "--cached", "--ignore-unmatch", p]); log("  摘掉", p) }
  catch (e) { log("  跳过", p, String(e.message).split("\n")[0].slice(0, 60)) }
}

heading("6. 压成单个 commit")
const tmpBranch = "_slim_" + Date.now()
git(["checkout", "--orphan", tmpBranch])
git(["add", "-A"])
try {
  git(["commit", "-m", "chore: 交接基线（源码 + 文档；模型权重与依赖不入库）\n\n由 scripts/git-slim.mjs 生成，旧历史见同级 zhiyu-git-backup-* 目录。"])
} catch (e) {
  log("提交失败：", String(e.message).slice(0, 300))
  log("备份在", bak)
  process.exit(1)
}
try { git(["branch", "-D", branch]) } catch {}
git(["branch", "-m", "main"])

heading("7. 清理对象库")
git(["gc", "--prune=now", "--aggressive"], { quiet: false })
log(git(["count-objects", "-vH"]).trim())

heading("完成 · 下一步")
log("  gh repo create zhiyu-nursing --private --source=. --push")
log("  或：git remote add origin git@github.com:USER/zhiyu-nursing.git && git push -u origin main")
log("备份目录（确认无误后可删）：", bak)
