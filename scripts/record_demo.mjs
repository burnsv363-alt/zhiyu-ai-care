/**
 * 智语 v2 · 预赛演示视频全自动 1080p 分幕实录脚本（Playwright）
 * - 录制 5 幕真实操作镜头（1920x1080），直接注入真实河南方言 WAV 驱动本机 SenseVoice-FT 与床旁免提通话
 * - 同步渲染品牌一致的 1080p 暖心人文颐养风片头封面卡与硬核实测数据收尾卡
 * - 输出精确时间戳 timeline.json，供 scripts/edit_demo_video.py 进行音画同步剪辑与压制
 */
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { chromium } from "playwright";

const ROOT = process.cwd();
const OUT_DIR = path.join(ROOT, "temp", "demo_video");
const CLIPS_DIR = path.join(OUT_DIR, "clips");
const CARDS_DIR = path.join(OUT_DIR, "cards");
const AUDIO_DIR = path.join(OUT_DIR, "audio_in");
const BASE = "http://127.0.0.1:3000";
const PW = "zhiyu-dev-2026";
const VIEWPORT = { width: 1920, height: 1080 };

fs.mkdirSync(CLIPS_DIR, { recursive: true });
fs.mkdirSync(CARDS_DIR, { recursive: true });
fs.mkdirSync(AUDIO_DIR, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** 准备供 Chromium --use-file-for-fake-audio-capture 注入的标准 16kHz PCM16 WAV（带前导与尾随静音）。 */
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

/** 创建一份临时测试文档，用于演示问答「上传文件不落库即时分析」。 */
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

/** 登录辅助 */
async function loginAs(page, username, password = PW) {
  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await sleep(400);
  await page.fill("#username", username);
  await page.fill("#password", password);
  await page.click("button.btn-main");
  await page.waitForURL((u) => !u.pathname.includes("/login"), { timeout: 15000 });
  await sleep(800);
}

async function launchBrowser(args = []) {
  for (const channel of ["chrome", "msedge"]) {
    try {
      return await chromium.launch({ channel, headless: true, args });
    } catch { /* 尝试下一个本机浏览器 */ }
  }
  return await chromium.launch({ headless: true, args });
}

/** 以独立 BrowserContext + Chrome CDP Screencast + 本机 ffmpeg 录制精准 1.0x 真实时序的 1920x1080 MP4 */
async function recordScene(name, { fakeWav = null } = {}, fn) {
  const args = [
    "--use-fake-ui-for-media-stream",
    "--autoplay-policy=no-user-gesture-required",
  ];
  if (fakeWav) {
    args.push("--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${fakeWav}`);
  }
  const browser = await launchBrowser(args);
  const context = await browser.newContext({
    viewport: VIEWPORT,
    permissions: ["microphone"],
    locale: "zh-CN",
  });
  const page = await context.newPage();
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
    } catch { /* 页面已关闭时忽略 */ }
    if (!recording) return;
    const nowMs = Date.now() - t0;
    const idx = String(frames.length).padStart(5, "0");
    const fp = path.join(frameDir, `f_${idx}.jpg`);
    fs.writeFileSync(fp, Buffer.from(ev.data, "base64"));
    frames.push({ fp, t: nowMs });
  });

  const marks = {};
  const mark = (k) => { marks[k] = Number(((Date.now() - t0) / 1000).toFixed(2)); };

  try {
    console.log(`[rec] 开始录制 ${name} ...`);
    t0 = Date.now();
    recording = true;
    await cdp.send("Page.startScreencast", {
      format: "jpeg",
      quality: 92,
      maxWidth: VIEWPORT.width,
      maxHeight: VIEWPORT.height,
      everyNthFrame: 1,
    });
    // 补一张首帧确保静态页也有起点
    await fn(page, mark);
    // 结束前再补一张尾帧确保最后状态完整保留
    const lastBuf = await page.screenshot({ type: "jpeg", quality: 92 });
    const endMs = Date.now() - t0;
    const lastFp = path.join(frameDir, `f_${String(frames.length).padStart(5, "0")}.jpg`);
    fs.writeFileSync(lastFp, lastBuf);
    frames.push({ fp: lastFp, t: endMs });
    mark("end");
    recording = false;
    try { await cdp.send("Page.stopScreencast"); } catch { /* 忽略 */ }
    await context.close();
  } finally {
    await browser.close();
  }

  // 生成 ffmpeg concat 清单（精确按帧间真实毫秒时长编码，确保 1.0x 真实速度不快不慢）
  const concatFile = path.join(frameDir, "list.txt");
  const lines = [];
  for (let i = 0; i < frames.length; i++) {
    const cur = frames[i];
    const nextT = i + 1 < frames.length ? frames[i + 1].t : cur.t + 120;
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
    "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
    target,
  ], { stdio: "ignore" });
  fs.rmSync(frameDir, { recursive: true, force: true });

  console.log(`[rec] 完成 ${name} -> ${target} (${marks.end}s, ${frames.length} frames)`, marks);
  return { file: target, duration: marks.end, marks };
}

/** 渲染 1080p 品牌片头卡与数据收尾卡 */
async function renderBrandCards() {
  const browser = await launchBrowser();
  const page = await browser.newPage({ viewport: VIEWPORT });

  const introHtml = `<!doctype html><html><head><meta charset="utf-8"><style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      width: 1920px; height: 1080px; overflow: hidden;
      font-family: "Microsoft YaHei", "PingFang SC", system-ui, sans-serif;
      background:
        radial-gradient(880px 520px at 14% 12%, rgba(229, 155, 71, 0.22), transparent 68%),
        radial-gradient(960px 600px at 88% 86%, rgba(29, 111, 138, 0.20), transparent 68%),
        radial-gradient(rgba(27, 38, 44, 0.04) 1.2px, transparent 1.2px),
        #f8f6f2;
      background-size: auto, auto, 26px 26px, auto;
      display: grid; place-items: center; color: #1b262c;
    }
    .box {
      width: 1520px; padding: 84px 96px; border-radius: 38px;
      background: rgba(255, 255, 255, 0.88);
      border: 1.5px solid #cfc6b6;
      box-shadow: 0 36px 80px -36px rgba(29, 111, 138, 0.28), inset 0 2px 0 #fff;
      position: relative; overflow: hidden;
    }
    .bar { position: absolute; top: 0; left: 0; right: 0; height: 8px; background: linear-gradient(90deg, #e59b47, #2b8fb0 55%, #1d6f8a); }
    .kicker {
      display: inline-flex; align-items: center; gap: 12px; padding: 10px 22px; border-radius: 999px;
      background: #e7f5ee; border: 1px solid #bfe2d0; color: #1c7c57; font-size: 24px; font-weight: 700; margin-bottom: 34px;
    }
    .dot { width: 12px; height: 12px; border-radius: 50%; background: #1c7c57; }
    .brand { display: flex; align-items: center; gap: 26px; margin-bottom: 24px; }
    .logo {
      width: 96px; height: 96px; border-radius: 26px;
      background: linear-gradient(145deg, #2e90b2, #1d6f8a 60%, #15566d);
      display: grid; place-items: center; box-shadow: 0 18px 34px -16px rgba(29,111,138,.6);
    }
    h1 { font-size: 74px; font-weight: 800; letter-spacing: 2px; }
    .sub { font-size: 34px; color: #465760; line-height: 1.55; max-width: 1120px; margin-top: 10px; }
    .pills { display: grid; grid-template-columns: repeat(4, 1fr); gap: 20px; margin-top: 52px; }
    .pill {
      padding: 24px 26px; border-radius: 22px; background: #fcfaf6; border: 1.5px solid #e4ddd0;
      box-shadow: 0 6px 18px -12px rgba(27,38,44,.16);
    }
    .pill b { display: block; font-size: 26px; color: #1d6f8a; margin-bottom: 8px; }
    .pill span { font-size: 20px; color: #596973; line-height: 1.45; }
    .foot { margin-top: 44px; font-size: 22px; color: #61717b; display: flex; justify-content: space-between; }
  </style></head><body>
    <div class="box">
      <div class="bar"></div>
      <div class="kicker"><span class="dot"></span>数智金水 · 青年黑客松 · 赛道二「AI 暖伴」实录演示</div>
      <div class="brand">
        <div class="logo">
          <svg width="68" height="68" viewBox="0 0 40 40" fill="none">
            <path d="M10.5 14.5C10.5 11.46 12.96 9 16 9H24C27.04 9 29.5 11.46 29.5 14.5V20.5C29.5 23.54 27.04 26 24 26H17.2L12.3 29.8C11.55 30.38 10.5 29.85 10.5 28.9V14.5Z" fill="#fff"/>
            <rect x="15.2" y="15.8" width="2.4" height="5.4" rx="1.2" fill="#1d6f8a"/>
            <rect x="19.1" y="13.2" width="2.4" height="9.6" rx="1.2" fill="#1d6f8a"/>
            <rect x="23.0" y="15.2" width="2.4" height="6.2" rx="1.2" fill="#2e90b2"/>
            <circle cx="29.8" cy="10.4" r="3.4" fill="#f3b264" stroke="#1d6f8a" stroke-width="1.4"/>
          </svg>
        </div>
        <div>
          <h1>智语 v2</h1>
        </div>
      </div>
      <div class="sub">养老机构内网私有化的护理员沟通辅助语音智能体<br/>听懂河南方言 · 记住每位老人 · 解放一线双手 · 守住安全红线</div>
      <div class="pills">
        <div class="pill"><b>本机方言微调</b><span>SenseVoice-FT 离线识别，音频不出院不落盘</span></div>
        <div class="pill"><b>床旁免提通话</b><span>自动断句播报，挂断一键起草护理记录</span></div>
        <div class="pill"><b>一人一库记忆</b><span>独立案例库 + 意图纠偏，越用越懂这位老人</span></div>
        <div class="pill"><b>人在环红线</b><span>L1 高危急诊拦截、改药拒答、未审不检索</span></div>
      </div>
      <div class="foot"><span>演示数据全部为虚构模拟 · 严守不诊断、不监控、不作员工考核红线</span><span>2026-12-04</span></div>
    </div>
  </body></html>`;

  await page.setContent(introHtml);
  await page.screenshot({ path: path.join(CARDS_DIR, "card_intro.png") });

  const outroHtml = `<!doctype html><html><head><meta charset="utf-8"><style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      width: 1920px; height: 1080px; overflow: hidden;
      font-family: "Microsoft YaHei", "PingFang SC", system-ui, sans-serif;
      background:
        radial-gradient(880px 520px at 85% 15%, rgba(229, 155, 71, 0.22), transparent 68%),
        radial-gradient(960px 600px at 14% 86%, rgba(29, 111, 138, 0.20), transparent 68%),
        #f8f6f2;
      display: grid; place-items: center; color: #1b262c;
    }
    .box {
      width: 1560px; padding: 72px 86px; border-radius: 38px;
      background: rgba(255, 255, 255, 0.92); border: 1.5px solid #cfc6b6;
      box-shadow: 0 36px 80px -36px rgba(29, 111, 138, 0.28);
      position: relative; overflow: hidden;
    }
    .bar { position: absolute; top: 0; left: 0; right: 0; height: 8px; background: linear-gradient(90deg, #1d6f8a, #2b8fb0 55%, #e59b47); }
    h2 { font-size: 52px; font-weight: 800; margin-bottom: 12px; }
    .lede { font-size: 25px; color: #596973; margin-bottom: 42px; }
    .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 24px; }
    .k {
      padding: 30px 30px; border-radius: 24px; background: #fcfaf6; border: 1.5px solid #e4ddd0;
    }
    .k .lbl { font-size: 21px; color: #596973; font-weight: 600; margin-bottom: 10px; }
    .k .val { font-size: 46px; font-weight: 800; color: #1d6f8a; margin-bottom: 8px; }
    .k.sage .val { color: #1c7c57; }
    .k.amber .val { color: #9a5712; }
    .k .sub { font-size: 19px; color: #61717b; line-height: 1.45; }
    .thanks {
      margin-top: 44px; padding-top: 28px; border-top: 1.5px dashed #cfc6b6;
      display: flex; justify-content: space-between; align-items: center;
      font-size: 28px; font-weight: 700; color: #15566d;
    }
    .thanks span:last-child { font-size: 21px; font-weight: 500; color: #61717b; }
  </style></head><body>
    <div class="box">
      <div class="bar"></div>
      <h2>实测工程验收成绩单</h2>
      <div class="lede">全栈可运行 · 纯离线兜底 · 每项指标均有自动化脚本与评测报告佐证</div>
      <div class="grid">
        <div class="k">
          <div class="lbl">河南方言独立测试集 CER</div>
          <div class="val">0.892 → 0.552</div>
          <div class="sub">本机 RTX 4060 微调 SenseVoiceSmall，CPU 推理中位 513ms</div>
        </div>
        <div class="k sage">
          <div class="lbl">护理高危词召回 &amp; 普通话防遗忘</div>
          <div class="val">100% / 0.000</div>
          <div class="sub">10 条高危基准零错字；THCHS-30 普通话 0.075 零退化</div>
        </div>
        <div class="k">
          <div class="lbl">护理问答 100 题离线回归</div>
          <div class="val">88.0%</div>
          <div class="sub">敏感越界拒答率 100% · 出处正确率 96.9% · 23.1ms</div>
        </div>
        <div class="k sage">
          <div class="lbl">自动化单元与集成测试</div>
          <div class="val">355 passed</div>
          <div class="sub">覆盖 8 条安全红线、授权双闸、沙箱隔离与调用链</div>
        </div>
        <div class="k amber">
          <div class="lbl">前端工程与适老无障碍</div>
          <div class="val">19 / 19 达标</div>
          <div class="sub">WCAG AA 对比度全过 · TypeScript 0 错误 · 0 处 any</div>
        </div>
        <div class="k">
          <div class="lbl">安全与伦理红线落地</div>
          <div class="val">8 / 8 硬闸</div>
          <div class="sub">不诊断 · 不监听 · 不考核员工 · 音频不出院不落盘</div>
        </div>
      </div>
      <div class="thanks">
        <span>智语 v2 · 用温润科技守护每一位照护者与老人</span>
        <span>感谢各位评委老师审阅</span>
      </div>
    </div>
  </body></html>`;

  await page.setContent(outroHtml);
  await page.screenshot({ path: path.join(CARDS_DIR, "card_outro.png") });
  await browser.close();
  console.log("[cards] 片头卡与实测收尾卡已生成");
}

async function main() {
  const force = process.argv.includes("--force");
  await renderBrandCards();
  const tlPath = path.join(OUT_DIR, "timeline.json");
  const timeline = fs.existsSync(tlPath) ? JSON.parse(fs.readFileSync(tlPath, "utf8")) : { scenes: {} };
  const saveTl = () => fs.writeFileSync(tlPath, JSON.stringify(timeline, null, 2), "utf8");

  async function maybeRecord(key, name, opts, fn) {
    const mp4 = path.join(CLIPS_DIR, `${name}.mp4`);
    if (!force && fs.existsSync(mp4) && fs.statSync(mp4).size > 50_000) {
      if (!timeline.scenes[key]) {
        const dur = Number(execFileSync("ffprobe", [
          "-v", "error", "-show_entries", "format=duration",
          "-of", "default=noprint_wrappers=1:nokey=1", mp4,
        ], { encoding: "utf8" }).trim());
        timeline.scenes[key] = { file: mp4, duration: Number(dur.toFixed(2)), marks: { end: Number(dur.toFixed(2)) } };
      }
      console.log(`[rec] 复用已录片段 ${name} (${timeline.scenes[key].duration}s)`);
      saveTl();
      return;
    }
    timeline.scenes[key] = await recordScene(name, opts, fn);
    saveTl();
  }

  // ── 幕 1：登录页 + 工作台欢迎卡速览 ──
  await maybeRecord("s01", "01_login", {}, async (page, mark) => {
    await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
    await sleep(2600);
    await page.fill("#username", "huli");
    await sleep(300);
    await page.fill("#password", PW);
    await sleep(400);
    await page.click("button.btn-main");
    await page.waitForURL((u) => u.pathname.includes("/m/staff"), { timeout: 15000 });
    await page.waitForSelector(".m2-welcome", { timeout: 15000 });
    mark("staff_ready");
    await sleep(2600);
  });

  // ── 幕 2A：按住说话注入真实河南话 h3.wav → SenseVoice-FT 转写核对 → 回复 ──
  await maybeRecord("s02a", "02a_voice_mic", { fakeWav: WAV_H3_IN }, async (page, mark) => {
    await loginAs(page, "huli");
    await page.waitForSelector(".m2-mic", { timeout: 15000 });
    await sleep(900);
    const mic = page.locator(".m2-composer .m2-mic");
    const box = await mic.boundingBox();
    mark("mic_press");
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await sleep(3800); // 完整录下 h3.wav（我今儿个晌午没吃饭。）
    await page.mouse.up();
    mark("mic_release");
    // 精确等待核对转写弹窗（#mic-review）出现
    await page.waitForSelector("#mic-review", { timeout: 20000 });
    mark("review_open");
    await sleep(1300);
    // 如果有「AI 方言顺句」按钮，点击展示顺句建议卡片
    const polishBtn = page.getByRole("button", { name: "AI 方言顺句" });
    if (await polishBtn.count() && await polishBtn.isEnabled()) {
      await polishBtn.click();
      await sleep(2200);
      const useSuggest = page.getByRole("button", { name: "采用建议" });
      if (await useSuggest.count()) {
        await useSuggest.click();
        await sleep(800);
      }
    }
    // 点击核对弹窗主按钮确认采用
    await page.locator(".m2-popup .m2-sheet-actions .m2-primary-btn").first().click();
    mark("voice_sent");
    await page.waitForSelector(".m2-turn-ai:not(.pending)", { timeout: 25000 });
    mark("voice_replied");
    await sleep(3000);
  });

  // ── 幕 2B：床旁免提语音通话注入真实河南话 h2.wav → 自动断句回复 → 静音 → 挂断一键记账 ──
  await maybeRecord("s02b", "02b_bedside_call", { fakeWav: WAV_H2_IN }, async (page, mark) => {
    await loginAs(page, "huli");
    await page.waitForSelector(".m2-call-btn", { timeout: 15000 });
    await sleep(900);
    await page.click(".m2-call-btn");
    await page.waitForSelector(".m2-call", { timeout: 10000 });
    mark("call_started");
    // 等待自动收音 + 静音断句 + 本机转写 + 回复卡出现
    await page.waitForSelector(".m2-call-card", { timeout: 25000 });
    mark("call_replied");
    await sleep(2500);
    // 点左下角静音
    await page.click(".m2-call-side");
    await sleep(1100);
    // 点右下角挂断记账
    await page.click(".m2-call-hangup");
    await page.waitForSelector(".m2-call-summary", { timeout: 10000 });
    mark("call_summary");
    await sleep(2200);
    // 如果需要回读勾选则勾上
    const cb = page.locator(".m2-call-summary input[type='checkbox']");
    if (await cb.count()) await cb.check();
    await page.locator(".m2-call-summary .m2-primary-btn").click();
    await sleep(1400);
  });

  // ── 幕 3：记忆对比（不同老人不同回复）+ 反馈纠错入库 + 记一笔 409 回读硬闸 ──
  await maybeRecord("s03", "03_memory_correct", {}, async (page, mark) => {
    await loginAs(page, "huli");
    await page.waitForSelector(".m2-welcome", { timeout: 15000 });
    // 关闭自动朗读保持清爽
    await page.click(".m2-header button[aria-label*='自动朗读']");
    await sleep(400);
    // 1. 当前老人发「我不想吃饭」
    await page.locator(".m2-example", { hasText: "我不想吃饭" }).click();
    await page.waitForSelector(".m2-turn-ai:not(.pending)", { timeout: 20000 });
    mark("elder1_reply");
    await sleep(2400);
    // 2. 切换另一位老人（含安全确认弹窗）
    await page.click(".m2-capsule");
    await sleep(700);
    const rows = page.locator(".m2-picker-row");
    const cnt = await rows.count();
    for (let i = 0; i < cnt; i++) {
      const on = await rows.nth(i).getAttribute("data-on");
      if (on !== "true") { await rows.nth(i).click(); break; }
    }
    await sleep(700);
    const confirmSwitch = page.getByRole("button", { name: "确认切换" });
    if (await confirmSwitch.count()) {
      await confirmSwitch.click();
    }
    await page.waitForSelector(".m2-welcome", { timeout: 10000 });
    await sleep(800);
    await page.locator(".m2-example", { hasText: "我不想吃饭" }).click();
    await page.waitForSelector(".m2-turn-ai:not(.pending)", { timeout: 20000 });
    mark("elder2_reply");
    await sleep(2200);
    // 3. 点「记下结果」展示意图反馈闭环
    await page.getByRole("button", { name: "记下结果" }).first().click();
    await sleep(1400);
    // 选一个老人反应并勾选核对保存
    const goodBtn = page.getByRole("button", { name: /好一些|有用|有帮助/ }).first();
    if (await goodBtn.count()) await goodBtn.click();
    const check = page.locator(".m2-popup input[type='checkbox']").first();
    if (await check.count()) await check.check();
    await sleep(600);
    const saveBtn = page.locator(".m2-popup .m2-primary-btn").first();
    if (await saveBtn.count() && await saveBtn.isEnabled()) {
      await saveBtn.click();
      await sleep(1600);
    } else {
      await page.keyboard.press("Escape");
      await sleep(500);
    }
    // 4. 切到记一笔测试 409 回读拦截
    await page.goto(`${BASE}/m/record`, { waitUntil: "networkidle" });
    await sleep(700);
    const ta = page.locator("textarea.m2-input").first();
    await ta.fill("晚上不肯吃降压药，已记录原话并报告护士");
    await sleep(700);
    await page.locator(".m2-primary-btn").first().click();
    await sleep(1800);
    mark("record_readback");
    // 勾回读再保存
    const rcb = page.locator("input[type='checkbox']").last();
    if (await rcb.count()) {
      await rcb.check();
      await sleep(500);
      await page.locator(".m2-primary-btn").last().click();
      await sleep(1800);
    }
  });

  // ── 幕 4：L1 高危红牌拦截 + 护理问答（出处/改药拒答/左侧多会话栏/临时文档分析） ──
  await maybeRecord("s04", "04_safety_qa", {}, async (page, mark) => {
    await loginAs(page, "huli");
    await page.waitForSelector(".m2-composer", { timeout: 15000 });
    await page.click(".m2-header button[aria-label*='自动朗读']");
    await sleep(300);
    // 1. L1 摔倒红牌
    await page.fill(".m2-composer textarea.m2-input", "他从床上摔下来了！");
    await page.click(".m2-send");
    await page.waitForSelector(".m2-turn-ai.l1", { timeout: 20000 });
    mark("l1_card");
    await sleep(3000);
    // 2. 切到护理问答
    await page.goto(`${BASE}/m/qa`, { waitUntil: "networkidle" });
    await sleep(600);
    // 关掉问答自动朗读
    await page.click(".m2-appbar button[aria-label*='自动朗读']");
    await sleep(300);
    // 点急救卡片（噎食）
    await page.locator(".m2-entry").first().click();
    await page.waitForSelector(".m2-answer", { timeout: 20000 });
    mark("qa_kb");
    await sleep(2400);
    // 3. 提问处方开药越界 → 触发敏感域拒答或医疗边界提醒
    await page.fill(".m2-composer input.m2-input", "老人发烧39度应该开哪种抗生素、每天吃几片？");
    await page.click(".m2-send");
    await page.waitForFunction(() => {
      const refuses = document.querySelectorAll(".m2-bubble.refuse").length;
      const answers = document.querySelectorAll(".m2-answer").length;
      return refuses >= 1 || answers >= 2;
    }, { timeout: 25000 });
    mark("qa_refuse");
    await sleep(2400);
    // 4. 展示左侧对话导航栏
    await page.click(".m2-ab-menu");
    await sleep(1400);
    await page.click(".m2-drawer-new");
    await sleep(600);
    // 5. 上传临时文档并分析
    const fileInput = page.locator("input[type='file']");
    await fileInput.setInputFiles(SAMPLE_DOC);
    await page.waitForSelector(".m2-docchip", { timeout: 15000 });
    await sleep(900);
    await page.fill(".m2-composer input.m2-input", "总结这份交接备忘的关键要点");
    await page.click(".m2-send");
    await page.waitForSelector(".m2-answer", { timeout: 25000 });
    mark("qa_doc");
    await sleep(2400);
  });

  // ── 幕 5：管理员桌面端治理（横幅/三类知识库/调用链/授权与模型/使用概览）+ 岗前沙箱隔离 ──
  await maybeRecord("s05", "05_admin_sandbox", {}, async (page, mark) => {
    await loginAs(page, "admin");
    await page.waitForSelector(".adm-hero", { timeout: 15000 });
    mark("admin_hero");
    await sleep(2200);
    // 知识库（三栏 + 抽屉看原文）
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
    // 调用链（4 项 KPI + 明细）
    await page.getByRole("button", { name: "调用链" }).click();
    await sleep(2400);
    mark("admin_trace");
    // 授权与模型
    await page.getByRole("button", { name: "授权与模型" }).click();
    await sleep(2000);
    // 使用概览（无员工排名）
    await page.getByRole("button", { name: "使用概览" }).click();
    await sleep(2000);
    // 最后闪一眼岗前练手沙箱（选晚秋 + 点「冷啊」情景考题命中递薄毯）
    await page.goto(`${BASE}/m/sandbox`, { waitUntil: "networkidle" });
    await sleep(1400);
    await page.locator(".m2-sandbox-card").first().click();
    await sleep(1000);
    await page.locator(".m2-tag").first().click();
    await sleep(600);
    await page.locator(".m2-primary-btn").first().click();
    await sleep(2200);
    mark("sandbox_done");
  });

  fs.writeFileSync(path.join(OUT_DIR, "timeline.json"), JSON.stringify(timeline, null, 2), "utf8");
  console.log("[rec] 全部 5 幕录制完成！timeline.json 已保存");
}

main().catch((e) => {
  console.error("[rec] 录制失败：", e);
  process.exit(1);
});
