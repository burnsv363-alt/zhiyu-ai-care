#!/usr/bin/env node
// 统一 Python 入口：优先 services/api/.venv（3.12），没有则系统 python。
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";

const root = process.cwd();
const venv = join(root, "services", "api", ".venv", "Scripts", "python.exe");
const py = process.platform === "win32" && existsSync(venv) ? venv : "python";
const r = spawnSync(py, process.argv.slice(2), { stdio: "inherit", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
process.exit(r.status ?? 1);