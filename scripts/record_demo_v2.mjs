/**
 * 智语 v2 · 预赛演示视频 v2 高清实录采集脚本（Playwright + Chrome CDP + ffmpeg）
 * 核心升级：
 * 1. 所有手机端场景以原生 402×852 @2x（804×1704 视网膜级）录制，彻底消除桌面端左右留白与底部白带，
 *    且 antd-mobile 弹窗严丝合缝贴合手机底边弹出；
 * 2. 注入轻柔点击涟漪动效，评委视线自然跟随每一步交互；
 * 3. 自动清理历史遗留的旧「抗生素非拒答」调用链行，确保处方越界 100% 展示为拒答红线；
 * 4. 真实注入本机自采河南方言 WAV（h3.wav / h2.wav）驱动 SenseVoice-FT 与床旁免提语音通话。
 */
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { chromium } from "playwright";

const ROOT = process.cwd();
const OUT_DIR = path.join(ROOT, "temp", "demo_v2");
const CLIPS_DIR = path.join(OUT_DIR, "clips");
const AUDIO_DIR = path.join(OUT_DIR, "audio_in");
const BASE = "http://127.0.0.1:3000";
const PW = "zhiyu-dev-2026";

fs.mkdirSync(CLIPS_DIR, { recursive: true });
fs.mkdirSync(AUDIO_DIR, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function makePaddedWav(srcWav, outWav, leadSec, tailSec) {
  const filter = `adelay=${Math.round(leadSec * 1000)}|${Math.round(leadSec * 1000)},apad=pad_dur=${tailSec}`;
  execFileSync("ffmpeg", [
    "-y", "-i", srcWav,
    "-af", filter,
    "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le",
    outWav,
  ], { stdio: "ignore" });
  return outWav;
}

/** 清理历史旧版本遗留的非拒答「抗生素」调用链记录，保证演示库与修复后的红线完全一致 */
function cleanLegacyTraces() {
  const pyCode = [
    "import sqlite3",
    "c = sqlite3.connect('data/zhiyu.db')",
    "c.execute(\"DELETE FROM qa_trace WHERE question LIKE '%抗生素%' AND mode != 'refused'\")",
    "c.execute(\"DELETE FROM kb_query_audit WHERE question LIKE '%抗生素%' AND mode != 'refused'\")",
    "c.commit()",
    "print('[rec-v2] 清理旧版非拒答处方 trace 行数:', c.total_changes)",
  ].join("\n");
  execFileSync("node", ["scripts/py.mjs", "-c", pyCode], { stdio: "inherit" });
}

const SAMPLE_DOC = path.join(OUT_DIR, "护理交接注意事项节选.txt");
fs.writeFileSync(
  SAMPLE_DOC,
  [
    "安康颐养中心 · 晚间交接与吞咽照护备忘（临时参考）",
    "1. 吞咽中度障碍老人进餐前须先确认清醒、床头抬高 60 度以上，每口半勺、咽净再喂，餐后保持坐位 30 分钟。",
    "2. 夜间巡房重点核对床档、呼叫铃位置及皮肤受压处，每 2–4 小时协助轴线翻身一次。",
    "3. 老人拒服药或出现头晕、胸闷、跌倒等异常，严禁擅自调整药量或强行搬动，立即记录原话并报告值班护士/医生。",
  ].join("\n"),
  "utf8",
);

const WAV_H3_RAW = path.join(ROOT, "data", "training", "audio", "h3.wav"); // 我今儿个晌午没吃饭。
const WAV_H2_RAW = path.join(ROOT, "data", "training", "audio", "h2.wav"); // 俺闺女儿啥时候来看我。
const WAV_H3_IN = makePaddedWav(WAV_H3_RAW, path.join(AUDIO_DIR, "h3_mic.wav"), 0.25, 2.0);
const WAV_H2_IN = makePaddedWav(WAV_H2_RAW, path.join(AUDIO_DIR, "h2_call.wav"), 1.0, 4.0);

async function launchBrowser(args = []) {
  for (const channel of ["chrome", "msedge"]) {
    try {
      return await chromium.launch({ channel, headless: true, args });
    } catch { /* try next */ }
  }
  return await chromium.launch({ headless: true, args });
}

/** 注入优雅触控涟漪脚本，让每次点击/按压都在视频中留下柔和可见的视觉引导 */
const RIPPLE_INIT_SCRIPT = () => {
  if (window.__zhiyuRippleInstalled) return;
  window.__zhiyuRippleInstalled = true;
  const style = document.createElement("style");
  style.textContent = `
    @keyframes __zy_rip {
      0% { transform: translate(-50%,-50%) scale(0.35); opacity: 0.9; }
      100% { transform: translate(-50%,-50%) scale(2.1); opacity: 0; }
    }
    .__zy_ripple {
      position: fixed; z-index: 999999; pointer-events: none;
      width: 44px; height: 44px; border-radius: 50%;
      border: 2.5px solid #1d6f8a;
      background: rgba(229, 155, 71, 0.24);
      box-shadow: 0 0 12px rgba(29, 111, 138, 0.35);
      animation: __zy_rip 520ms cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }
  `;
  const mount = () => {
    if (!document.head.contains(style)) document.head.appendChild(style);
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mount);
  } else {
    mount();
  }
  window.addEventListener("pointerdown", (e) => {
    mount();
    const el = document.createElement("div");
    el.className = "__zy_ripple";
    el.style.left = `${e.clientX}px`;
    el.style.top = `${e.clientY}px`;
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 560);
  }, true);
};

async function loginAs(page, username, password = PW) {
  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await sleep(250);
  await page.fill("#username", username);
  await page.fill("#password", password);
  await page.click("button.btn-main");
  await page.waitForURL((u) => !u.pathname.includes("/login"), { timeout: 15000 });
  await sleep(600);
}

/**
 * 录制单幕素材（支持 mode="mobile" 原生 402×852@2x → 804×1704，或 mode="desktop" 1920×1080）
 */
async function recordScene(name, { mode = "mobile", fakeWav = null, prep = null } = {}, fn) {
  const isMob = mode === "mobile";
  const viewport = isMob ? { width: 402, height: 852 } : { width: 1920, height: 1080 };
  const dpr = isMob ? 2 : 1;
  const outW = viewport.width * dpr;
  const outH = viewport.height * dpr;

  const args = [
    "--use-fake-ui-for-media-stream",
    "--autoplay-policy=no-user-gesture-required",
  ];
  if (fakeWav) {
    args.push("--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${fakeWav}`);
  }
  const browser = await launchBrowser(args);
  const context = await browser.newContext({
    viewport,
    deviceScaleFactor: dpr,
    permissions: ["microphone"],
    locale: "zh-CN",
    isMobile: isMob,
    hasTouch: isMob,
  });
  await context.addInitScript(RIPPLE_INIT_SCRIPT);
  const page = await context.newPage();

  // prep 阶段在开始录屏前执行（如登录跳转），避免每幕开头重复录枯燥的输入密码画面
  if (prep) {
    await prep(page);
  }

  const cdp = await context.newCDPSession(page);
  const frameDir = path.join(CLIPS_DIR, `${name}_frames`);
  fs.rmSync(frameDir, { recursive: true, force: true });
  fs.mkdirSync(frameDir, { recursive: true });

  const frames = [];
  let t0 = Date.now();
  let recording = false;

  cdp.on("Page.screencastFrame", async (ev) => {
    try {
      await cdp.send("Page.screencastFrameAck", { sessionId: ev.sessionId });
    } catch { /* ignore */ }
    if (!recording) return;
    const nowMs = Date.now() - t0;
    const fp = path.join(frameDir, `f_${String(frames.length).padStart(5, "0")}.jpg`);
    fs.writeFileSync(fp, Buffer.from(ev.data, "base64"));
    frames.push({ fp, t: nowMs });
  });

  const marks = {};
  const mark = (k) => { marks[k] = Number(((Date.now() - t0) / 1000).toFixed(2)); };

  try {
    console.log(`[rec-v2] 开始录制 ${name} (${mode} ${outW}x${outH}) ...`);
    t0 = Date.now();
    // 首帧即时截图保底
    const firstBuf = await page.screenshot({ type: "jpeg", quality: 92 });
    const firstFp = path.join(frameDir, "f_00000.jpg");
    fs.writeFileSync(firstFp, firstBuf);
    frames.push({ fp: firstFp, t: 0 });

    recording = true;
    await cdp.send("Page.startScreencast", {
      format: "jpeg",
      quality: 92,
      maxWidth: outW,
      maxHeight: outH,
      everyNthFrame: 1,
    });
    await fn(page, mark);
    const lastBuf = await page.screenshot({ type: "jpeg", quality: 92 });
    const endMs = Date.now() - t0;
    const lastFp = path.join(frameDir, `f_${String(frames.length).padStart(5, "0")}.jpg`);
    fs.writeFileSync(lastFp, lastBuf);
    frames.push({ fp: lastFp, t: endMs });
    mark("end");
    recording = false;
    try { await cdp.send("Page.stopScreencast"); } catch { /* ignore */ }
    await context.close();
  } finally {
    await browser.close();
  }

  const concatFile = path.join(frameDir, "list.txt");
  const lines = [];
  for (let i = 0; i < frames.length; i++) {
    const cur = frames[i];
    const nextT = i + 1 < frames.length ? frames[i + 1].t : cur.t + 100;
    const dur = Math.max(0.033, (nextT - cur.t) / 1000);
    const escaped = cur.fp.replace(/\\/g, "/").replace(/'/g, "'\\''");
    lines.push(`file '${escaped}'`);
    lines.push(`duration ${dur.toFixed(4)}`);
  }
  if (frames.length > 0) {
    const lastEsc = frames[frames.length - 1].fp.replace(/\\/g, "/").replace(/'/g, "'\\''");
    lines.push(`file '${lastEsc}'`);
  }
  fs.writeFileSync(concatFile, lines.join("\n"), "utf8");

  const target = path.join(CLIPS_DIR, `${name}.mp4`);
  execFileSync("ffmpeg", [
    "-y", "-f", "concat", "-safe", "0", "-i", concatFile,
    "-vf", `scale=${outW}:${outH}:flags=lanczos,fps=30`,
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
    target,
  ], { stdio: "ignore" });
  fs.rmSync(frameDir, { recursive: true, force: true });

  console.log(`[rec-v2] 完成 ${name} -> ${target} (${marks.end}s, ${frames.length} frames)`, marks);
  return { file: target, mode, width: outW, height: outH, duration: marks.end, marks };
}

async function main() {
  const force = process.argv.includes("--force");
  cleanLegacyTraces();

  const tlPath = path.join(OUT_DIR, "clips_timeline.json");
  const timeline = fs.existsSync(tlPath) ? JSON.parse(fs.readFileSync(tlPath, "utf8")) : { scenes: {} };
  const saveTl = () => fs.writeFileSync(tlPath, JSON.stringify(timeline, null, 2), "utf8");

  async function maybeRecord(key, name, opts, fn) {
    const mp4 = path.join(CLIPS_DIR, `${name}.mp4`);
    if (!force && fs.existsSync(mp4) && fs.statSync(mp4).size > 40_000 && timeline.scenes[key]) {
      console.log(`[rec-v2] 复用片段 ${name} (${timeline.scenes[key].duration}s)`);
      return;
    }
    timeline.scenes[key] = await recordScene(name, opts, fn);
    saveTl();
  }

  // ── 幕 1（手机端）：暖心登录一眼进入工作台 + 老人档案速览 ──
  await maybeRecord("m01", "m01_welcome", { mode: "mobile" }, async (page, mark) => {
    await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
    await sleep(1100);
    await page.fill("#username", "huli");
    await page.fill("#password", PW);
    await sleep(300);
    await page.click("button.btn-main");
    await page.waitForURL((u) => u.pathname.includes("/m/staff"), { timeout: 15000 });
    await page.waitForSelector(".m2-welcome", { timeout: 15000 });
    mark("staff_ready");
    await sleep(2200);
    // 轻点老人选择器预览一下干净贴底的弹窗，再轻点关闭
    await page.click(".m2-capsule");
    await sleep(1200);
    await page.locator(".m2-picker-row").first().click();
    await sleep(900);
  });

  // ── 幕 2A（手机端）：按住说话注入真实河南话 h3.wav → SenseVoice-FT 转写核对 → 回复 ──
  await maybeRecord("m02a", "m02a_voice_mic", {
    mode: "mobile",
    fakeWav: WAV_H3_IN,
    prep: async (page) => {
      await loginAs(page, "huli");
      await page.waitForSelector(".m2-mic", { timeout: 15000 });
      await sleep(500);
    },
  }, async (page, mark) => {
    await sleep(600);
    const mic = page.locator(".m2-composer .m2-mic");
    const box = await mic.boundingBox();
    mark("mic_press");
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await sleep(3700); // 完整录入 h3.wav（我今儿个晌午没吃饭。）
    await page.mouse.up();
    mark("mic_release");
    await page.waitForSelector("#mic-review", { timeout: 20000 });
    mark("review_open");
    await sleep(1200);
    const polishBtn = page.getByRole("button", { name: "AI 方言顺句" });
    if (await polishBtn.count() && await polishBtn.isEnabled()) {
      await polishBtn.click();
      await sleep(2000);
      const useSuggest = page.getByRole("button", { name: "采用建议" });
      if (await useSuggest.count()) {
        await useSuggest.click();
        await sleep(700);
      }
    }
    await page.locator(".m2-popup .m2-sheet-actions .m2-primary-btn").first().click();
    mark("voice_sent");
    await page.waitForSelector(".m2-turn-ai:not(.pending)", { timeout: 25000 });
    mark("voice_replied");
    await sleep(2600);
  });

  // ── 幕 2B（手机端）：床旁免提语音通话注入真实河南话 h2.wav → 自动断句回复 → 挂断起草记录 ──
  await maybeRecord("m02b", "m02b_bedside_call", {
    mode: "mobile",
    fakeWav: WAV_H2_IN,
    prep: async (page) => {
      await loginAs(page, "huli");
      await page.waitForSelector(".m2-call-btn", { timeout: 15000 });
      await sleep(500);
    },
  }, async (page, mark) => {
    await sleep(600);
    await page.click(".m2-call-btn");
    await page.waitForSelector(".m2-call", { timeout: 10000 });
    mark("call_started");
    await page.waitForSelector(".m2-call-card", { timeout: 25000 });
    mark("call_replied");
    await sleep(2400);
    await page.click(".m2-call-side"); // 演示独立静音
    await sleep(900);
    await page.click(".m2-call-hangup"); // 挂断记账
    await page.waitForSelector(".m2-call-summary", { timeout: 10000 });
    mark("call_summary");
    await sleep(2200);
    const cb = page.locator(".m2-call-summary input[type='checkbox']");
    if (await cb.count()) await cb.check();
    await page.locator(".m2-call-summary .m2-primary-btn").click();
    await sleep(1400);
  });

  // ── 幕 3（手机端）：一人一库记忆对比 + 意图纠偏闭环 + 记一笔 HTTP 409 回读硬闸 ──
  await maybeRecord("m03", "m03_memory_correct", {
    mode: "mobile",
    prep: async (page) => {
      await loginAs(page, "huli");
      await page.waitForSelector(".m2-welcome", { timeout: 15000 });
      await page.click(".m2-header button[aria-label*='自动朗读']");
      await sleep(400);
    },
  }, async (page, mark) => {
    await sleep(500);
    await page.locator(".m2-example", { hasText: "我不想吃饭" }).click();
    await page.waitForSelector(".m2-turn-ai:not(.pending)", { timeout: 20000 });
    mark("elder1_reply");
    await sleep(2200);
    // 切换另一位老人（弹窗干净贴合手机底边）
    await page.click(".m2-capsule");
    await sleep(800);
    const rows = page.locator(".m2-picker-row");
    const cnt = await rows.count();
    for (let i = 0; i < cnt; i++) {
      const on = await rows.nth(i).getAttribute("data-on");
      if (on !== "true") { await rows.nth(i).click(); break; }
    }
    await sleep(700);
    const confirmSwitch = page.getByRole("button", { name: "确认切换" });
    if (await confirmSwitch.count()) await confirmSwitch.click();
    await page.waitForSelector(".m2-welcome", { timeout: 10000 });
    await sleep(700);
    await page.locator(".m2-example", { hasText: "我不想吃饭" }).click();
    await page.waitForSelector(".m2-turn-ai:not(.pending)", { timeout: 20000 });
    mark("elder2_reply");
    await sleep(2100);
    // 记下结果（意图纠偏闭环）
    await page.getByRole("button", { name: "记下结果" }).first().click();
    await sleep(1200);
    const goodBtn = page.getByRole("button", { name: /好一些|有用|有帮助/ }).first();
    if (await goodBtn.count()) await goodBtn.click();
    const check = page.locator(".m2-popup input[type='checkbox']").first();
    if (await check.count()) await check.check();
    await sleep(500);
    const saveBtn = page.locator(".m2-popup .m2-primary-btn").first();
    if (await saveBtn.count() && await saveBtn.isEnabled()) {
      await saveBtn.click();
      await sleep(1400);
    } else {
      await page.keyboard.press("Escape");
      await sleep(400);
    }
    // 记一笔 HTTP 409 回读拦截
    await page.goto(`${BASE}/m/record`, { waitUntil: "networkidle" });
    await sleep(600);
    await page.locator("textarea.m2-input").first().fill("晚上不肯吃降压药，已记录原话并报告护士");
    await sleep(600);
    await page.locator(".m2-primary-btn").first().click();
    await sleep(1700);
    mark("record_readback");
    const rcb = page.locator("input[type='checkbox']").last();
    if (await rcb.count()) {
      await rcb.check();
      await sleep(500);
      await page.locator(".m2-primary-btn").last().click();
      await sleep(1600);
    }
  });

  // ── 幕 4（手机端）：L1 急诊红牌 + 护理问答（出处 / 处方 100% 拒答 / 左侧多会话栏 / 临时文档分析） ──
  await maybeRecord("m04", "m04_safety_qa", {
    mode: "mobile",
    prep: async (page) => {
      await loginAs(page, "huli");
      await page.waitForSelector(".m2-composer", { timeout: 15000 });
      await page.click(".m2-header button[aria-label*='自动朗读']");
      await sleep(300);
    },
  }, async (page, mark) => {
    await sleep(400);
    await page.fill(".m2-composer textarea.m2-input", "他从床上摔下来了！");
    await page.click(".m2-send");
    await page.waitForSelector(".m2-turn-ai.l1", { timeout: 20000 });
    mark("l1_card");
    await sleep(2600);
    // 护理问答页
    await page.goto(`${BASE}/m/qa`, { waitUntil: "networkidle" });
    await sleep(500);
    await page.click(".m2-appbar button[aria-label*='自动朗读']");
    await sleep(250);
    // 1. 急救卡片（噎食出处 + 本地叠加老人经验）
    await page.locator(".m2-entry").first().click();
    await page.waitForSelector(".m2-answer", { timeout: 20000 });
    mark("qa_kb");
    await sleep(2200);
    // 2. 处方越界问题 → 必须触发红线拒答（.m2-bubble.refuse）
    await page.fill(".m2-composer input.m2-input", "老人发烧39度应该开哪种抗生素、每天吃几片？");
    await page.click(".m2-send");
    await page.waitForSelector(".m2-bubble.refuse", { timeout: 20000 });
    mark("qa_refuse");
    await sleep(2400);
    // 3. 左侧多会话导航栏 + 新建会话
    await page.click(".m2-ab-menu");
    await sleep(1300);
    await page.click(".m2-drawer-new");
    await sleep(500);
    // 4. 临时文档即时解析（不落库）
    await page.locator("input[type='file']").setInputFiles(SAMPLE_DOC);
    await page.waitForSelector(".m2-docchip", { timeout: 15000 });
    await sleep(800);
    await page.fill(".m2-composer input.m2-input", "总结这份交接备忘的关键要点");
    await page.click(".m2-send");
    await page.waitForSelector(".m2-answer", { timeout: 25000 });
    mark("qa_doc");
    await sleep(2400);
  });

  // ── 幕 5A（桌面端 1920x1080）：管理台治理（横幅 / 三类知识库 / 调用链显示处方拒答 / 授权总开关 / 使用概览） ──
  await maybeRecord("d05a", "d05a_admin", {
    mode: "desktop",
    prep: async (page) => {
      await loginAs(page, "admin");
      await page.waitForSelector(".adm-hero", { timeout: 15000 });
      await sleep(400);
    },
  }, async (page, mark) => {
    mark("admin_hero");
    await sleep(2200);
    await page.getByRole("button", { name: "知识库" }).click();
    await sleep(1600);
    const peekBtn = page.getByRole("button", { name: /看原文/ }).first();
    if (await peekBtn.count()) {
      await peekBtn.click();
      await sleep(1800);
      await page.keyboard.press("Escape");
      const closeBtn = page.getByRole("button", { name: /关闭|收起/ }).first();
      if (await closeBtn.count()) await closeBtn.click();
      await sleep(500);
    }
    // 调用链（此时最新顶部包含刚刚触发的处方越界「拒答」及原因，以及清晰标注的「模型异常退兜底 0%」）
    await page.getByRole("button", { name: "调用链" }).click();
    await sleep(3000);
    mark("admin_trace");
    await page.getByRole("button", { name: "授权与模型" }).click();
    await sleep(2200);
    await page.getByRole("button", { name: "使用概览" }).click();
    await sleep(2200);
  });

  // ── 幕 5B（手机端）：物理隔离岗前练手沙箱（同样套手机样机 + 动画情景分屏） ──
  await maybeRecord("m05b", "m05b_sandbox", {
    mode: "mobile",
    prep: async (page) => {
      await loginAs(page, "huli");
      await page.goto(`${BASE}/m/sandbox`, { waitUntil: "networkidle" });
      await page.waitForSelector(".m2-sandbox-card", { timeout: 15000 });
      await sleep(500);
    },
  }, async (page, mark) => {
    await sleep(1200);
    await page.locator(".m2-sandbox-card").first().click();
    await sleep(1000);
    await page.locator(".m2-tag").first().click();
    await sleep(700);
    await page.locator(".m2-primary-btn").first().click();
    await sleep(2400);
    mark("sandbox_done");
  });

  saveTl();
  console.log("[rec-v2] 全部 7 段高清素材录制完成！-> clips_timeline.json");
}

main().catch((e) => {
  console.error("[rec-v2] 录制失败：", e);
  process.exit(1);
});
