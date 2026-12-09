#!/usr/bin/env node
/** 一条命令起 web(3000) + api(8000) + voice(8010)；Ctrl+C 一起收走。voice 缺失不阻塞主流程。
 *  --https：生成自签证书并让 web 走 HTTPS（手机真机调麦克风必需，需在手机上信任该证书）。
 *  web 监听 0.0.0.0，手机通过局域网 IP 访问；api 只监听 127.0.0.1，由 web 端 /api 反代过去。
 *  局域网地址按网卡名过滤（跳过 VMware/VirtualBox/Hyper-V 等虚拟网卡），并打印手机扫码地址。 */
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import { join } from "node:path";

// .env 由启动脚本注入（代码不偷偷加载）；已存在的进程 env 优先。gitignore 保证不入 git。
const envFile = join(process.cwd(), ".env");
if (existsSync(envFile)) {
  for (const line of readFileSync(envFile, "utf8").split("\n")) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$/);
    if (m && !(m[1] in process.env)) process.env[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
}

const isWin = process.platform === "win32";
const procs = [];
let closing = false;

function run(name, cmd, args, color, opts = {}) {
  const child = spawn(cmd, args, {
    stdio: ["ignore", "pipe", "pipe"],
    shell: isWin && cmd === "pnpm",
    env: { ...process.env, FORCE_COLOR: "1", PYTHONIOENCODING: "utf-8" },
    ...opts,
  });
  const tag = `[\x1b[${color}m${name}\x1b[0m] `;
  const pipe = (stream, to) => {
    let buf = "";
    stream.on("data", (d) => {
      buf += d.toString();
      const lines = buf.split("\n");
      buf = lines.pop() ?? "";
      for (const line of lines) if (line.trim()) to.write(tag + line + "\n");
    });
  };
  pipe(child.stdout, process.stdout);
  pipe(child.stderr, process.stderr);
  child.on("exit", (code) => {
    if (!closing) console.log(tag + "exited with code " + code);
  });
  procs.push(child);
  return child;
}

function shutdown() {
  if (closing) return;
  closing = true;
  console.log("\n[dev] 收工，正在停子进程…");
  for (const p of procs) {
    try {
      if (isWin) spawn("taskkill", ["/pid", String(p.pid), "/T", "/F"], { stdio: "ignore" });
      else p.kill("SIGTERM");
    } catch {}
  }
  setTimeout(() => process.exit(0), 600);
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

const apiPy = ["services/api/.venv/Scripts/python.exe", "services/api/.venv/bin/python"]
  .map((p) => join(process.cwd(), p.split("/").join(isWin ? "\\" : "/")))
  .find((p) => existsSync(p));
if (!apiPy) {
  console.error("[dev] 缺 services/api/.venv：先跑 uv venv services/api/.venv --python 3.12 并安装 requirements.txt");
  process.exit(1);
}

// voice 依赖（faster-whisper/onnxruntime）与 api 共用同一个 venv：没有独立 .venv-voice 时回退到 api venv。
// voice.server 只用 stdlib + faster_whisper，多一个 venv 就多一处会不同步的安装。
const voicePy = [
  ".venv-voice/Scripts/python.exe",
  ".venv-voice/bin/python",
  "services/api/.venv/Scripts/python.exe",
  "services/api/.venv/bin/python",
]
  .map((p) => join(process.cwd(), p.split("/").join(isWin ? "\\" : "/")))
  .find((p) => existsSync(p));

const useHttps = process.argv.includes("--https");
const webPort = process.env.WEB_PORT || "3000";
const apiPort = process.env.API_PORT || "8000";
const voicePort = process.env.VOICE_PORT || "8010";

// 虚拟网卡（VMware/Hyper-V/Docker/WSL/回环）手机连不到，一律不进手机地址列表。
const VIRTUAL = /vmware|virtualbox|hyper-?v|vethernet|loopback|docker|wsl|tap|tun|tailscale|zerotier/i;

function lanIfaces() {
  const out = [];
  for (const [alias, list] of Object.entries(os.networkInterfaces())) {
    if (VIRTUAL.test(alias)) continue;
    for (const i of list || []) {
      if (!i || i.family !== "IPv4" || i.internal) continue;
      if (i.address.startsWith("169.254.")) continue;
      out.push({ alias, ip: i.address });
    }
  }
  return out;
}

async function ensureHttpsCerts(ips) {
  const dir = join(process.cwd(), "certs");
  const key = join(dir, "dev-key.pem");
  const cert = join(dir, "dev-cert.pem");
  const stamp = join(dir, "dev-ips.txt");
  const want = ["127.0.0.1", ...ips].sort().join(",");
  const have = existsSync(stamp) ? readFileSync(stamp, "utf8").trim() : "";
  if (existsSync(key) && existsSync(cert) && have === want) return { key, cert };
  mkdirSync(dir, { recursive: true });

  const hasOpenssl = spawnSync("openssl", ["version"], { encoding: "utf8" }).status === 0;
  if (hasOpenssl) {
    const alts = ["DNS.1=localhost", "IP.1=127.0.0.1", ...want.split(",").map((ip, i) => `IP.${i + 2}=${ip}`)];
    const cnf = join(dir, "openssl-dev.cnf");
    writeFileSync(cnf, ["[req]", "distinguished_name=dn", "x509_extensions=v3", "prompt=no",
      "[dn]", "CN=zhiyu-dev", "[v3]", "basicConstraints=CA:FALSE", "subjectAltName=@alt",
      "[alt]", ...alts].join("\n"));
    const r = spawnSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes",
      "-keyout", key, "-out", cert, "-days", "825", "-config", cnf], { encoding: "utf8" });
    if (r.status !== 0) {
      console.error("[dev] openssl 证书生成失败：" + (r.stderr || r.error));
      process.exit(1);
    }
  } else {
    // 没装 openssl 时用纯 JS 的 selfsigned 生成同一份证书（SAN 里带上所有局域网 IP）。
    const selfsigned = (await import("selfsigned")).default;
    const altNames = [
      { type: 2, value: "localhost" },
      ...want.split(",").map((ip) => ({ type: 7, ip })),
    ];
    // selfsigned 3.x 的 generate 是 async，漏 await 会拿到 Promise，写出 undefined 直接把 dev 起崩。
    const pems = await selfsigned.generate([{ name: "commonName", value: "zhiyu-dev" }], {
      days: 825, keySize: 2048, algorithm: "sha256",
      extensions: [
        { name: "basicConstraints", cA: false },
        { name: "subjectAltName", altNames },
      ],
    });
    writeFileSync(key, pems.private);
    writeFileSync(cert, pems.cert);
  }
  writeFileSync(stamp, want);
  console.log("[dev] 已生成自签证书 certs/dev-cert.pem（手机首次访问需点「继续前往」）");
  return { key, cert };
}

const httpsPort = process.env.HTTPS_PORT || "3001";
const ifaces = lanIfaces();
console.log(`[dev] web → http://127.0.0.1:${webPort}（桌面用这个，localhost 算安全上下文，麦克风可用）`);
for (const { alias, ip } of ifaces) {
  const mobileScheme = useHttps ? "https" : "http";
  const mobilePort = useHttps ? httpsPort : webPort;
  console.log(`[dev] 手机（${alias} 网段）→ ${mobileScheme}://${ip}:${mobilePort}/m/staff`);
}
if (ifaces.length === 0) {
  console.log("[dev] ⚠ 没找到手机可达的局域网地址：确认电脑已连 Wi-Fi/热点，且手机与其在同一网络；Windows 防火墙需放行 Node.js。");
}
console.log(`[dev] api → http://127.0.0.1:${apiPort}/health（仅本机，web 端 /api 反代）`);

// 手机扫码：打印第一个可用地址的二维码，省得手输 IP。
if (ifaces.length > 0 && process.env.DEV_QR !== "0") {
  try {
    const qrcode = (await import("qrcode-terminal")).default;
    const url = useHttps
      ? `https://${ifaces[0].ip}:${httpsPort}/m/staff`
      : `http://${ifaces[0].ip}:${webPort}/m/staff`;
    console.log(`[dev] 手机扫码打开：${url}`);
    qrcode.generate(url, { small: true });
  } catch {
    // 没装二维码库就跳过，不影响启动
  }
}

// Next 一律跑 http：桌面 http://127.0.0.1:3000 直接能开（localhost 是安全上下文，麦克风照样可用）。
// --https 不再改 web 协议，而是再开一个 https 影子端口（默认 3001）反代到 3000——
// 手机必须 https 才能调麦克风，桌面又不必受自签证书的气，两边都顺。
const webArgs = ["--filter", "@zhiyu/web", "exec", "next", "dev", "-H", "0.0.0.0", "-p", webPort];
run("web", "pnpm", webArgs, "36");

if (useHttps) {
  const { key, cert } = await ensureHttpsCerts(ifaces.map((i) => i.ip));
  const { readFileSync } = await import("node:fs");
  const httpsMod = await import("node:https");
  const httpMod = await import("node:http");
  const upstream = { host: "127.0.0.1", port: Number(webPort) };
  const shadow = httpsMod.createServer(
    { key: readFileSync(key), cert: readFileSync(cert) },
    (req, res) => {
      const up = httpMod.request(
        { ...upstream, method: req.method, path: req.url, headers: { ...req.headers, host: `127.0.0.1:${webPort}` } },
        (r) => {
          res.writeHead(r.statusCode || 502, r.headers);
          r.pipe(res);
        },
      );
      up.on("error", () => {
        res.writeHead(502, { "content-type": "text/plain; charset=utf-8" });
        res.end("web 还没起来，等两秒再刷");
      });
      req.pipe(up);
    },
  );
  // HMR 的 websocket 也要转，否则 https 端页面不热更新（不影响功能）
  shadow.on("upgrade", (req, socket) => {
    const up = httpMod.request({
      ...upstream, method: req.method, path: req.url,
      headers: { ...req.headers, host: `127.0.0.1:${webPort}` },
    });
    up.on("upgrade", (r, upSocket, upHead) => {
      const lines = Object.entries(r.headers).map(([k, v]) => `${k}: ${v}`).join("\r\n");
      socket.write(`HTTP/1.1 101 Switching Protocols\r\n${lines}\r\n\r\n`);
      if (upHead?.length) socket.write(upHead);
      upSocket.pipe(socket);
      socket.pipe(upSocket);
    });
    up.on("error", () => socket.destroy());
    up.end();
  });
  shadow.listen(Number(httpsPort), "0.0.0.0", () => {
    console.log(`[dev] 手机语音入口（https 影子端口）→ https://127.0.0.1:${httpsPort}/m/staff`);
  });
}
// API 侧认 VOICE_URL：跟 VOICE_PORT 联动，避免改端口后 API 仍打默认 8010。
// Windows 上 uvicorn --reload 用 CTRL_C_EVENT 结束旧 worker，会把同控制台的 node 一起打停，
// 表现为「一改后端代码 dev 整体退出」。所以 reload 改成显式开启：API_RELOAD=1 pnpm dev。
const apiArgs = ["-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", apiPort];
if (process.env.API_RELOAD === "1") apiArgs.push("--reload");
run("api", apiPy, apiArgs, "33", {
  cwd: join(process.cwd(), "services", "api"),
  env: { ...process.env, FORCE_COLOR: "1", PYTHONIOENCODING: "utf-8", VOICE_URL: `http://127.0.0.1:${voicePort}` },
});
if (voicePy) {
  console.log(`[dev] voice → http://127.0.0.1:${voicePort}/health`);
  run("voice", voicePy, ["-m", "voice.server"], "35", { cwd: join(process.cwd(), "services") });
} else {
  console.log("[dev] 没找到可用的 Python 环境，语音输入不可用（打字记录不受影响）");
}
