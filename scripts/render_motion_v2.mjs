/**
 * 智语 v2 · 30fps 电影级动态视觉舞台 & 3D 手机样机遮罩渲染器（Chromium 逐帧确定性渲染 + ffmpeg）
 * 产出：
 * 1. assets/bezel_frame.png       — 1920x1080 透明中空 3D 钛金属手机样机边框 + 灵动岛遮罩
 * 2. motion/intro.mp4             — 6.0s 动感冷开场（声波痛点钩子 → 品牌揭示，杜绝 20 秒静止画面）
 * 3. motion/stage_m01..m05b.mp4   — 6 套 10.0s 30fps 动态情景右侧动画舞台（彻底消灭竖屏左右留白）
 * 4. motion/outro.mp4             — 16.5s 逐卡弹入式硬核实测成绩单（口径严谨、绝无争议数字）
 */
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { chromium } from "playwright";

const ROOT = process.cwd();
const OUT_DIR = path.join(ROOT, "temp", "demo_v2");
const ASSETS_DIR = path.join(OUT_DIR, "assets");
const MOTION_DIR = path.join(OUT_DIR, "motion");
const FPS = 30;

fs.mkdirSync(ASSETS_DIR, { recursive: true });
fs.mkdirSync(MOTION_DIR, { recursive: true });

async function launchBrowser() {
  for (const channel of ["chrome", "msedge"]) {
    try {
      return await chromium.launch({ channel, headless: true });
    } catch { /* try next */ }
  }
  return await chromium.launch({ headless: true });
}

/** 渲染 1920x1080 透明中空手机样机边框（屏幕开窗 x=146, y=72, w=406, h=860, rx=34） */
async function renderBezelOverlay(browser) {
  const outPng = path.join(ASSETS_DIR, "bezel_frame.png");
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const html = `<!doctype html><html><head><meta charset="utf-8"><style>
    html, body { margin:0; padding:0; width:1920px; height:1080px; background:transparent; overflow:hidden; }
  </style></head><body>
    <svg width="1920" height="1080" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="chassis" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#354650"/>
          <stop offset="45%" stop-color="#1e2a31"/>
          <stop offset="100%" stop-color="#141d22"/>
        </linearGradient>
        <linearGradient id="rim" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#6c828f" stop-opacity="0.85"/>
          <stop offset="50%" stop-color="#2b3a42" stop-opacity="0.4"/>
          <stop offset="100%" stop-color="#536875" stop-opacity="0.75"/>
        </linearGradient>
        <mask id="screenCut">
          <rect x="0" y="0" width="1920" height="1080" fill="white"/>
          <rect x="146" y="72" width="406" height="860" rx="34" ry="34" fill="black"/>
        </mask>
      </defs>
      <!-- 侧边实体按键 -->
      <rect x="123" y="210" width="5" height="46" rx="2.5" fill="#2c3b44"/>
      <rect x="123" y="274" width="5" height="72" rx="2.5" fill="#2c3b44"/>
      <rect x="123" y="360" width="5" height="72" rx="2.5" fill="#2c3b44"/>
      <rect x="570" y="295" width="5" height="96" rx="2.5" fill="#2c3b44"/>
      <!-- 手机外壳（中空开窗） -->
      <g mask="url(#screenCut)">
        <rect x="128" y="54" width="442" height="896" rx="50" ry="50" fill="url(#chassis)"/>
        <rect x="130" y="56" width="438" height="892" rx="48" ry="48" fill="none" stroke="url(#rim)" stroke-width="2.5"/>
        <rect x="144" y="70" width="410" height="864" rx="35" ry="35" fill="none" stroke="#0d1418" stroke-width="4"/>
      </g>
      <!-- 内屏柔和描边 + 顶部迷你听筒条 -->
      <rect x="146" y="72" width="406" height="860" rx="34" ry="34" fill="none" stroke="rgba(255,255,255,0.14)" stroke-width="1.5"/>
      <rect x="311" y="61" width="76" height="6" rx="3" fill="#0d1317" opacity="0.85"/>
      <circle cx="402" cy="64" r="3" fill="#17242c"/>
    </svg>
  </body></html>`;
  await page.setContent(html);
  await page.screenshot({ path: outPng, omitBackground: true });
  await page.close();
  console.log("[motion-v2] 已渲染 3D 手机样机遮罩 ->", outPng);
  return outPng;
}

/** 确定性 30fps 动画渲染管线：逐帧调用 window.__setTime(t) 并直连 ffmpeg image2pipe 压制 */
async function renderAnimatedHtml(browser, html, durationSec, outMp4, label) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  await page.setContent(html, { waitUntil: "load" });
  const totalFrames = Math.round(durationSec * FPS);

  const ff = spawn("ffmpeg", [
    "-y",
    "-f", "image2pipe",
    "-vcodec", "mjpeg",
    "-framerate", String(FPS),
    "-i", "-",
    "-c:v", "libx264",
    "-preset", "veryfast",
    "-crf", "17",
    "-pix_fmt", "yuv420p",
    outMp4,
  ], { stdio: ["pipe", "ignore", "pipe"] });

  let ffErr = "";
  ff.stderr.on("data", (d) => { ffErr += d.toString(); });

  for (let i = 0; i < totalFrames; i++) {
    const t = i / FPS;
    await page.evaluate((sec) => {
      if (typeof window.__setTime === "function") window.__setTime(sec);
    }, t);
    const buf = await page.screenshot({ type: "jpeg", quality: 92 });
    if (!ff.stdin.write(buf)) {
      await new Promise((res) => ff.stdin.once("drain", res));
    }
  }
  ff.stdin.end();
  await new Promise((res, rej) => {
    ff.on("close", (code) => (code === 0 ? res() : rej(new Error(`ffmpeg 渲染失败(${label}): ${ffErr.slice(-800)}`))));
  });
  await page.close();
  console.log(`[motion-v2] 渲染完成 ${label} (${durationSec}s, ${totalFrames}f) -> ${outMp4}`);
}

const COMMON_CSS = `
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1920px; height: 1080px; overflow: hidden;
    font-family: "Microsoft YaHei", "PingFang SC", system-ui, sans-serif;
    background: #f8f6f2; color: #1b262c; position: relative;
  }
  .bg-grid {
    position: absolute; inset: 0;
    background-image: radial-gradient(rgba(27,38,44,0.045) 1.2px, transparent 1.2px);
    background-size: 26px 26px;
  }
  .orb { position: absolute; border-radius: 50%; filter: blur(70px); pointer-events: none; }
`;

/** 1. 动感冷开场（6.0s）：声波痛点钩子 → 品牌揭示 */
function buildIntroHtml() {
  return `<!doctype html><html><head><meta charset="utf-8"><style>
    ${COMMON_CSS}
    .stage { position: absolute; inset: 0; display: grid; place-items: center; }
    #phase1, #phase2 { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; }
    .kicker {
      display: inline-flex; align-items: center; gap: 10px;
      padding: 10px 24px; border-radius: 999px;
      background: rgba(255,255,255,0.88); border: 1.5px solid #dfd6c6;
      color: #9a5712; font-size: 24px; font-weight: 700; margin-bottom: 30px;
      box-shadow: 0 10px 26px -14px rgba(154,87,18,0.28);
    }
    .kdot { width: 11px; height: 11px; border-radius: 50%; background: #e59b47; }
    .quote {
      font-size: 76px; font-weight: 800; color: #1b262c; letter-spacing: 2px;
      text-align: center; margin-bottom: 24px;
    }
    .quote span { color: #1d6f8a; }
    .subq { font-size: 34px; color: #52636d; font-weight: 500; text-align: center; }
    .wave { display: flex; align-items: center; justify-content: center; gap: 10px; height: 92px; margin-top: 42px; }
    .wbar { width: 10px; border-radius: 99px; background: linear-gradient(180deg, #e59b47, #1d6f8a); }

    /* Phase 2: Brand reveal */
    .brand-card {
      width: 1440px; padding: 66px 84px; border-radius: 38px;
      background: rgba(255,255,255,0.92); border: 1.5px solid #d5ccbc;
      box-shadow: 0 40px 90px -38px rgba(21,86,109,0.28), inset 0 2px 0 #fff;
      position: relative; overflow: hidden;
    }
    .top-bar { position: absolute; top: 0; left: 0; right: 0; height: 8px; background: linear-gradient(90deg, #e59b47, #2b8fb0 55%, #1d6f8a); }
    .b-row { display: flex; align-items: center; gap: 28px; margin-bottom: 18px; }
    .logo {
      width: 96px; height: 96px; border-radius: 26px;
      background: linear-gradient(145deg, #2e90b2, #1d6f8a 60%, #15566d);
      display: grid; place-items: center; box-shadow: 0 18px 34px -14px rgba(29,111,138,0.58);
    }
    .b-title { font-size: 72px; font-weight: 800; letter-spacing: 2px; color: #1b262c; }
    .b-tag {
      margin-left: auto; padding: 10px 22px; border-radius: 999px;
      background: #e7f5ee; border: 1px solid #bfe2d0; color: #1c7c57; font-size: 22px; font-weight: 700;
    }
    .b-sub { font-size: 32px; color: #465760; line-height: 1.5; margin-bottom: 38px; }
    .pillars { display: grid; grid-template-columns: repeat(3, 1fr); gap: 22px; }
    .pl {
      padding: 26px 28px; border-radius: 22px; background: #fcfaf6; border: 1.5px solid #e4ddd0;
      box-shadow: 0 10px 24px -16px rgba(27,38,44,0.18);
    }
    .pl b { display: block; font-size: 27px; color: #1d6f8a; margin-bottom: 8px; }
    .pl span { font-size: 20px; color: #596973; line-height: 1.45; }
  </style></head><body>
    <div class="orb" id="orb1" style="width:760px;height:760px;left:-140px;top:-160px;background:rgba(229,155,71,0.22);"></div>
    <div class="orb" id="orb2" style="width:820px;height:820px;right:-160px;bottom:-200px;background:rgba(29,111,138,0.20);"></div>
    <div class="bg-grid"></div>
    <div class="stage">
      <div id="phase1">
        <div class="kicker" id="p1k"><span class="kdot"></span>数智金水 · 青年黑客松 · 赛道二「AI 暖伴」</div>
        <div class="quote" id="p1q">“俺今儿个<span>晌午</span>没吃饭……”</div>
        <div class="subq" id="p1s">养老院一线，听懂一句河南话、记住每位老人习惯，究竟有多难？</div>
        <div class="wave" id="wave"></div>
      </div>
      <div id="phase2" style="opacity:0; pointer-events:none;">
        <div class="brand-card" id="bcard">
          <div class="top-bar"></div>
          <div class="b-row">
            <div class="logo">
              <svg width="68" height="68" viewBox="0 0 40 40" fill="none">
                <path d="M10.5 14.5C10.5 11.46 12.96 9 16 9H24C27.04 9 29.5 11.46 29.5 14.5V20.5C29.5 23.54 27.04 26 24 26H17.2L12.3 29.8C11.55 30.38 10.5 29.85 10.5 28.9V14.5Z" fill="#fff"/>
                <rect x="15.2" y="15.8" width="2.4" height="5.4" rx="1.2" fill="#1d6f8a"/>
                <rect x="19.1" y="13.2" width="2.4" height="9.6" rx="1.2" fill="#1d6f8a"/>
                <rect x="23.0" y="15.2" width="2.4" height="6.2" rx="1.2" fill="#2e90b2"/>
                <circle cx="29.8" cy="10.4" r="3.4" fill="#f3b264" stroke="#1d6f8a" stroke-width="1.4"/>
              </svg>
            </div>
            <div class="b-title">智语 v2</div>
            <div class="b-tag">内网私有化 · 音频不出院</div>
          </div>
          <div class="b-sub">护理员沟通辅助语音智能体 —— 老人零操作，解放一线双手</div>
          <div class="pillars">
            <div class="pl" id="pl0"><b>听懂河南方言</b><span>本机微调 SenseVoice-FT 离线识别，中位耗时仅 0.5 秒</span></div>
            <div class="pl" id="pl1"><b>记住每位老人</b><span>一人一库独立档案与纠偏闭环，越用越懂照护细节</span></div>
            <div class="pl" id="pl2"><b>守住安全红线</b><span>L1 急诊红牌、处方 100% 拒答、未审不检索、不监听不考核</span></div>
          </div>
        </div>
      </div>
    </div>
    <script>
      const wave = document.getElementById("wave");
      const bars = [];
      for (let i = 0; i < 28; i++) {
        const b = document.createElement("div");
        b.className = "wbar";
        wave.appendChild(b);
        bars.push(b);
      }
      const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
      const easeOut = (x) => 1 - Math.pow(1 - clamp(x, 0, 1), 3);

      window.__setTime = (t) => {
        document.getElementById("orb1").style.transform = \`translate(\${Math.sin(t*0.9)*28}px, \${Math.cos(t*0.7)*22}px)\`;
        document.getElementById("orb2").style.transform = \`translate(\${Math.cos(t*0.8)*-28}px, \${Math.sin(t*0.6)*-22}px)\`;

        // Phase 1: 0.0 -> 2.75s (fade out 2.35..2.85s)
        const p1Out = 1 - easeOut((t - 2.35) / 0.45);
        const p1 = document.getElementById("phase1");
        p1.style.opacity = String(p1Out);
        p1.style.transform = \`translateY(\${(1 - p1Out) * -28}px) scale(\${0.96 + 0.04 * p1Out})\`;

        const kIn = easeOut(t / 0.45);
        document.getElementById("p1k").style.opacity = String(kIn);
        document.getElementById("p1k").style.transform = \`translateY(\${(1 - kIn) * 20}px)\`;

        const qIn = easeOut((t - 0.2) / 0.55);
        document.getElementById("p1q").style.opacity = String(qIn);
        document.getElementById("p1q").style.transform = \`translateY(\${(1 - qIn) * 28}px)\`;

        const sIn = easeOut((t - 0.65) / 0.55);
        document.getElementById("p1s").style.opacity = String(sIn);
        document.getElementById("p1s").style.transform = \`translateY(\${(1 - sIn) * 20}px)\`;

        bars.forEach((b, i) => {
          const env = Math.sin((i / (bars.length - 1)) * Math.PI);
          const h = 16 + env * 72 * (0.45 + 0.55 * Math.abs(Math.sin(t * 7.2 + i * 0.48)));
          b.style.height = \`\${h.toFixed(1)}px\`;
        });

        // Phase 2: 2.55 -> 6.0s
        const p2In = easeOut((t - 2.55) / 0.55);
        const p2 = document.getElementById("phase2");
        p2.style.opacity = String(p2In);
        p2.style.transform = \`translateY(\${(1 - p2In) * 34}px) scale(\${0.97 + 0.03 * p2In})\`;

        [0, 1, 2].forEach((idx) => {
          const e = easeOut((t - (3.05 + idx * 0.25)) / 0.48);
          const el = document.getElementById("pl" + idx);
          el.style.opacity = String(e);
          el.style.transform = \`translateY(\${(1 - e) * 24}px)\`;
        });
      };
    </script>
  </body></html>`;
}

/** 2. 手机分屏动态情景舞台（左：3D 手机阴影底座；右：定制动态情景插画 + 逐项动画卡片） */
function buildMobileStageHtml(cfg) {
  return `<!doctype html><html><head><meta charset="utf-8"><style>
    ${COMMON_CSS}
    /* 左侧手机底座投影 */
    .phone-shadow {
      position: absolute; left: 128px; top: 54px; width: 442px; height: 896px;
      border-radius: 50px; background: #19242a;
      box-shadow: 0 38px 76px -24px rgba(21, 56, 72, 0.34), 0 12px 26px -10px rgba(21, 56, 72, 0.22);
    }
    /* 右侧动态情景舞台（x=636, y=54, w=1164, h=896 与手机顶底绝对平齐） */
    .right-panel {
      position: absolute; left: 636px; top: 54px; width: 1164px; height: 896px;
      border-radius: 34px; padding: 40px 46px;
      background: rgba(255, 255, 255, 0.86);
      border: 1.5px solid #d9d0c1;
      box-shadow: 0 28px 64px -32px rgba(27,38,44,0.18), inset 0 2px 0 rgba(255,255,255,0.95);
      display: flex; flex-direction: column; overflow: hidden;
    }
    .panel-bar {
      position: absolute; top: 0; left: 0; right: 0; height: 6px;
      background: ${cfg.barGrad || "linear-gradient(90deg, #e59b47, #2b8fb0 58%, #1d6f8a)"};
    }
    .head-row { display: flex; align-items: center; justify-content: space-between; margin-bottom: 18px; }
    .chap-pill {
      display: inline-flex; align-items: center; gap: 10px;
      padding: 8px 20px; border-radius: 999px;
      background: ${cfg.pillBg || "#e4f2f7"}; border: 1px solid ${cfg.pillBorder || "#bfe0ec"};
      color: ${cfg.pillColor || "#15566d"}; font-size: 21px; font-weight: 800;
    }
    .live-dot { width: 10px; height: 10px; border-radius: 50%; background: ${cfg.dotColor || "#1c7c57"}; }
    .brand-mini { font-size: 20px; font-weight: 700; color: #6b7b84; letter-spacing: 0.5px; }
    .title { font-size: 44px; font-weight: 800; color: #1b262c; line-height: 1.25; margin-bottom: 10px; }
    .desc { font-size: 22px; color: #52636d; line-height: 1.5; margin-bottom: 24px; }

    /* 动态场景模拟区 */
    .scene-box {
      position: relative; height: 320px; border-radius: 26px; margin-bottom: 24px;
      background: ${cfg.sceneBg || "linear-gradient(135deg, #fdf7ec 0%, #f3f9fb 60%, #e9f4f8 100%)"};
      border: 1.5px solid #dfd7c8; overflow: hidden;
      display: flex; align-items: center; justify-content: center; padding: 20px 28px;
    }
    /* 三张递进亮点卡片 */
    .steps { display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; flex: 1; }
    .st {
      padding: 22px 22px; border-radius: 22px; background: #fcfaf6;
      border: 1.5px solid #e6dfd2; display: flex; flex-direction: column; justify-content: space-between;
      box-shadow: 0 8px 20px -14px rgba(27,38,44,0.14);
    }
    .st-num {
      display: inline-flex; align-items: center; justify-content: center;
      width: 34px; height: 34px; border-radius: 11px; margin-bottom: 12px;
      background: ${cfg.pillBg || "#e4f2f7"}; color: ${cfg.pillColor || "#15566d"};
      font-size: 18px; font-weight: 800;
    }
    .st b { display: block; font-size: 23px; color: #1b262c; margin-bottom: 8px; }
    .st p { font-size: 18px; color: #596973; line-height: 1.5; }
    .st-foot { margin-top: 14px; font-size: 16px; font-weight: 700; color: #1c7c57; }
    ${cfg.extraCss || ""}
  </style></head><body>
    <div class="orb" id="orbA" style="width:680px;height:680px;left:-100px;top:-120px;background:rgba(229,155,71,0.18);"></div>
    <div class="orb" id="orbB" style="width:760px;height:760px;right:-140px;bottom:-160px;background:rgba(29,111,138,0.17);"></div>
    <div class="bg-grid"></div>
    <div class="phone-shadow"></div>
    <div class="right-panel">
      <div class="panel-bar"></div>
      <div class="head-row">
        <div class="chap-pill"><span class="live-dot" id="ldot"></span>${cfg.chapter}</div>
        <div class="brand-mini">智语 v2 · AI 暖伴实时实录</div>
      </div>
      <div class="title" id="htitle">${cfg.title}</div>
      <div class="desc" id="hdesc">${cfg.desc}</div>
      <div class="scene-box" id="sceneBox">${cfg.sceneHtml}</div>
      <div class="steps">
        ${cfg.cards.map((c, idx) => `
          <div class="st" id="card${idx}">
            <div>
              <div class="st-num">0${idx + 1}</div>
              <b>${c.title}</b>
              <p>${c.text}</p>
            </div>
            <div class="st-foot">${c.foot}</div>
          </div>
        `).join("")}
      </div>
    </div>
    <script>
      const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
      const easeOut = (x) => 1 - Math.pow(1 - clamp(x, 0, 1), 3);
      window.__setTime = (t) => {
        document.getElementById("orbA").style.transform = \`translate(\${Math.sin(t*0.7)*22}px, \${Math.cos(t*0.6)*18}px)\`;
        document.getElementById("orbB").style.transform = \`translate(\${Math.cos(t*0.8)*-22}px, \${Math.sin(t*0.5)*-18}px)\`;
        document.getElementById("ldot").style.opacity = String(0.55 + 0.45 * Math.sin(t * 4.5));

        const hIn = 1;
        document.getElementById("htitle").style.opacity = "1";
        document.getElementById("hdesc").style.opacity = "1";

        const activeCard = Math.floor((t / 8.0) * 3) % 3;
        [0, 1, 2].forEach((i) => {
          const el = document.getElementById("card" + i);
          el.style.opacity = "1";
          const isOn = i === activeCard;
          el.style.borderColor = isOn ? "#2b8fb0" : "#e6dfd2";
          el.style.transform = isOn ? "translateY(-3px)" : "translateY(0px)";
          el.style.boxShadow = isOn
            ? "0 14px 28px -16px rgba(29,111,138,0.28)"
            : "0 8px 20px -14px rgba(27,38,44,0.14)";
        });
        ${cfg.animJs || ""}
      };
    </script>
  </body></html>`;
}

/** 3. 逐卡弹入式实测成绩单收尾（55.5s，精确踩点旁白「第一/第二/第三/第四/19项/结语」） */
function buildOutroHtml() {
  const cards = [
    {
      cls: "",
      tag: "河南方言自训 ASR",
      val: "字错率相对下降 38%",
      sub: "本机微调 SenseVoice-FT 离线识别 · 语音推理中位仅 0.5 秒",
      pct: 88,
      tStart: 5.4,
    },
    {
      cls: "sage",
      tag: "高危词 & 普通话防遗忘",
      val: "100% 召回 · 零错字",
      sub: "10 条高危基准全命中 · 普通话未见集零退化 · 不伪造置信度",
      pct: 100,
      tStart: 14.8,
    },
    {
      cls: "",
      tag: "护理问答百题离线评测",
      val: "88.0% · 100% 拒答",
      sub: "出处正确率 96.9% · 本地知识检索 23ms · 处方越界全拦截",
      pct: 92,
      tStart: 23.2,
    },
    {
      cls: "sage",
      tag: "后端全链路自动化测试",
      val: "356 项全绿通过",
      sub: "完整覆盖 8 条安全红线、HTTP 409 回读闸与沙箱物理隔离",
      pct: 100,
      tStart: 35.8,
    },
    {
      cls: "amber",
      tag: "适老无障碍与前端质量",
      val: "19 / 19 项全达标",
      sub: "WCAG AA 对比度全过 · TypeScript 0 错误 · 0 处 any",
      pct: 100,
      tStart: 39.7,
    },
  ];

  return `<!doctype html><html><head><meta charset="utf-8"><style>
    ${COMMON_CSS}
    .wrap {
      position: absolute; inset: 48px 86px 48px; border-radius: 38px; padding: 54px 66px;
      background: rgba(255,255,255,0.92); border: 1.5px solid #cfc6b6;
      box-shadow: 0 36px 84px -36px rgba(29,111,138,0.28), inset 0 2px 0 #fff;
      display: flex; flex-direction: column; overflow: hidden;
    }
    .top-bar { position: absolute; top:0; left:0; right:0; height:8px; background: linear-gradient(90deg, #1d6f8a, #2b8fb0 55%, #e59b47); }
    .hd { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 10px; }
    .hd h2 { font-size: 50px; font-weight: 800; color: #1b262c; }
    .hd span { font-size: 22px; font-weight: 700; color: #1c7c57; background: #e7f5ee; border: 1px solid #bfe2d0; padding: 7px 18px; border-radius: 999px; }
    .lede { font-size: 24px; color: #52636d; margin-bottom: 34px; }
    .grid {
      display: grid; grid-template-columns: repeat(6, 1fr); gap: 22px; flex: 1; align-content: start;
    }
    .mc {
      grid-column: span 2; padding: 28px 30px; border-radius: 26px;
      background: #fcfaf6; border: 1.5px solid #e3dbcd;
      box-shadow: 0 12px 28px -18px rgba(27,38,44,0.2);
      display: flex; flex-direction: column; justify-content: space-between;
      opacity: 0;
    }
    .mc.wide { grid-column: span 3; }
    .mc .tag { font-size: 20px; font-weight: 700; color: #596973; margin-bottom: 10px; }
    .mc .val { font-size: 35px; font-weight: 800; color: #1d6f8a; margin-bottom: 10px; letter-spacing: 0.3px; white-space: nowrap; }
    .mc.sage .val { color: #1c7c57; }
    .mc.amber .val { color: #9a5712; }
    .mc .sub { font-size: 18.5px; color: #596973; line-height: 1.5; margin-bottom: 16px; }
    .bar-bg { height: 8px; border-radius: 99px; background: #ebe5d9; overflow: hidden; }
    .bar-fill { height: 100%; border-radius: 99px; background: linear-gradient(90deg, #2b8fb0, #1d6f8a); width: 0%; }
    .mc.sage .bar-fill { background: linear-gradient(90deg, #2fa277, #1c7c57); }
    .mc.amber .bar-fill { background: linear-gradient(90deg, #e59b47, #9a5712); }

    .closing {
      margin-top: auto; padding-top: 24px; border-top: 1.5px dashed #cfc6b6;
      display: flex; align-items: center; justify-content: space-between; opacity: 0;
    }
    .cl-left { display: flex; align-items: center; gap: 16px; font-size: 28px; font-weight: 800; color: #15566d; }
    .cl-logo {
      width: 48px; height: 48px; border-radius: 14px;
      background: linear-gradient(145deg, #2e90b2, #15566d); display: grid; place-items: center;
    }
    .cl-right { font-size: 22px; font-weight: 600; color: #61717b; }
  </style></head><body>
    <div class="orb" id="oo1" style="width:780px;height:780px;right:-120px;top:-150px;background:rgba(229,155,71,0.20);"></div>
    <div class="orb" id="oo2" style="width:820px;height:820px;left:-140px;bottom:-180px;background:rgba(29,111,138,0.18);"></div>
    <div class="bg-grid"></div>
    <div class="wrap">
      <div class="top-bar"></div>
      <div class="hd" id="ohd">
        <h2>全栈实测工程成绩单</h2>
        <span>每项指标均有自动化脚本与评测报告佐证</span>
      </div>
      <div class="lede" id="olede">纯离线可用 · 语音识别 / 本地检索 / 端到端链路分项实测，不混淆口径、不伪造置信度</div>
      <div class="grid">
        ${cards.map((c, idx) => `
          <div class="mc ${c.cls} ${idx >= 3 ? "wide" : ""}" id="mc${idx}" data-t="${c.tStart}" data-pct="${c.pct}">
            <div>
              <div class="tag">${c.tag}</div>
              <div class="val">${c.val}</div>
              <div class="sub">${c.sub}</div>
            </div>
            <div class="bar-bg"><div class="bar-fill" id="bf${idx}"></div></div>
          </div>
        `).join("")}
      </div>
      <div class="closing" id="oclosing">
        <div class="cl-left">
          <div class="cl-logo">
            <svg width="32" height="32" viewBox="0 0 40 40" fill="none">
              <path d="M10.5 14.5C10.5 11.46 12.96 9 16 9H24C27.04 9 29.5 11.46 29.5 14.5V20.5C29.5 23.54 27.04 26 24 26H17.2L12.3 29.8C11.55 30.38 10.5 29.85 10.5 28.9V14.5Z" fill="#fff"/>
              <rect x="15.2" y="15.8" width="2.4" height="5.4" rx="1.2" fill="#1d6f8a"/>
              <rect x="19.1" y="13.2" width="2.4" height="9.6" rx="1.2" fill="#1d6f8a"/>
              <rect x="23.0" y="15.2" width="2.4" height="6.2" rx="1.2" fill="#2e90b2"/>
              <circle cx="29.8" cy="10.4" r="3.4" fill="#f3b264"/>
            </svg>
          </div>
          <span>智语 v2 · 用温润科技守护每一位一线照护者与老人</span>
        </div>
        <div class="cl-right">感谢各位评委老师审阅</div>
      </div>
    </div>
    <script>
      const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
      const spring = (x) => {
        const p = clamp(x, 0, 1);
        return 1 - Math.pow(1 - p, 3) * Math.cos(p * Math.PI * 1.15);
      };
      const easeOut = (x) => 1 - Math.pow(1 - clamp(x, 0, 1), 3);

      window.__setTime = (t) => {
        document.getElementById("oo1").style.transform = \`translate(\${Math.sin(t*0.6)*24}px, \${Math.cos(t*0.5)*18}px)\`;
        document.getElementById("oo2").style.transform = \`translate(\${Math.cos(t*0.7)*-24}px, \${Math.sin(t*0.6)*-18}px)\`;

        const hIn = easeOut(t / 0.65);
        document.getElementById("ohd").style.opacity = String(hIn);
        document.getElementById("ohd").style.transform = \`translateY(\${(1 - hIn) * 20}px)\`;
        document.getElementById("olede").style.opacity = String(easeOut((t - 0.25) / 0.6));

        for (let i = 0; i < 5; i++) {
          const el = document.getElementById("mc" + i);
          const t0 = parseFloat(el.dataset.t);
          const pct = parseFloat(el.dataset.pct);
          const p = clamp((t - t0) / 0.65, 0, 1);
          const sp = spring(p);
          el.style.opacity = String(easeOut((t - t0) / 0.35));
          el.style.transform = \`translateY(\${(1 - sp) * 34}px) scale(\${0.92 + 0.08 * sp})\`;
          // 刚弹入时带一圈柔和青蓝高亮，随后渐隐
          const glow = Math.max(0, 1 - Math.abs(t - (t0 + 0.6)) / 1.1);
          el.style.borderColor = glow > 0.15 ? \`rgba(29,111,138,\${(0.35 + 0.55*glow).toFixed(2)})\` : "#e3dbcd";
          document.getElementById("bf" + i).style.width = \`\${(pct * easeOut((t - t0 - 0.15) / 0.85)).toFixed(1)}%\`;
        }

        const cIn = easeOut((t - 45.4) / 0.8);
        const cl = document.getElementById("oclosing");
        cl.style.opacity = String(cIn);
        cl.style.transform = \`translateY(\${(1 - cIn) * 18}px)\`;
      };
    </script>
  </body></html>`;
}

/** 6 套手机端右侧动画情景配置 */
const MOBILE_STAGES = {
  m01: {
    chapter: "01 · 暖心护眼工作台",
    title: "老人零操作，护理员打开即用",
    desc: "晨间查房一键进入手机工作台，床号、吞咽等级与过敏预警全在眼前。",
    sceneHtml: `
      <svg width="1040" height="270" viewBox="0 0 1040 270" fill="none">
        <!-- 晨光窗景与照护情景卡片 -->
        <rect x="20" y="24" width="320" height="222" rx="22" fill="#fff" stroke="#dfd6c6" stroke-width="1.5"/>
        <circle cx="84" cy="84" r="30" fill="#fdf3e4" stroke="#e59b47" stroke-width="2"/>
        <text x="84" y="92" text-anchor="middle" fill="#9a5712" font-size="24" font-weight="800">吴</text>
        <text x="130" y="76" fill="#1b262c" font-size="24" font-weight="800">208 床 · 老吴</text>
        <text x="130" y="106" fill="#596973" font-size="16">二级照护 · 河南方言偏好</text>
        <rect x="44" y="136" width="124" height="34" rx="17" fill="#fdf3e4" stroke="#edd2a8"/>
        <text x="106" y="159" text-anchor="middle" fill="#9a5712" font-size="16" font-weight="700">吞咽：中度</text>
        <rect x="178" y="136" width="136" height="34" rx="17" fill="#fdecef" stroke="#f0c2c9"/>
        <text x="246" y="159" text-anchor="middle" fill="#c2293a" font-size="16" font-weight="700">青霉素过敏</text>
        <rect x="44" y="186" width="270" height="38" rx="12" fill="#f3f9fb" stroke="#c7e2ec"/>
        <text x="179" y="211" text-anchor="middle" fill="#15566d" font-size="16" font-weight="600">床旁核对一目了然，告别翻厚纸质本</text>

        <!-- 动态连接流线 -->
        <path id="m01flow" d="M358 135 C 430 135, 430 135, 505 135" stroke="#1d6f8a" stroke-width="4" stroke-dasharray="10 8" stroke-linecap="round"/>
        <circle id="m01dot" cx="358" cy="135" r="8" fill="#e59b47"/>

        <!-- 右侧无障碍护眼色卡 -->
        <rect x="524" y="24" width="494" height="222" rx="22" fill="#fff" stroke="#dfd6c6" stroke-width="1.5"/>
        <text x="556" y="68" fill="#1b262c" font-size="23" font-weight="800">专为一线照护打磨的护眼界面</text>
        <rect x="556" y="92" width="196" height="58" rx="14" fill="#f8f6f2" stroke="#cfc6b6"/>
        <text x="576" y="118" fill="#1b262c" font-size="17" font-weight="700">象牙暖白底色</text>
        <text x="576" y="140" fill="#596973" font-size="14">夜班巡房柔和不刺眼</text>
        <rect x="772" y="92" width="214" height="58" rx="14" fill="#e7f5ee" stroke="#bfe2d0"/>
        <text x="792" y="118" fill="#1c7c57" font-size="17" font-weight="700">19/19 对比度达标</text>
        <text x="792" y="140" fill="#1c7c57" font-size="14">WCAG AA 大字大按钮</text>
        <rect x="556" y="168" width="430" height="52" rx="14" fill="#e4f2f7" stroke="#bfe0ec"/>
        <text x="771" y="200" text-anchor="middle" fill="#15566d" font-size="18" font-weight="700">底部弹窗严丝合缝 · 单手拇指轻松触达</text>
      </svg>
    `,
    animJs: `
      const p = (t % 2.4) / 2.4;
      document.getElementById("m01dot").setAttribute("cx", String(358 + 147 * p));
      document.getElementById("m01flow").setAttribute("stroke-dashoffset", String(-t * 36));
    `,
    cards: [
      { title: "护眼暖心视觉", text: "象牙暖白与护眼青蓝配色，夜班查房不刺眼，文字对比度全达标。", foot: "✓ WCAG AA 19/19 达标" },
      { title: "风险标签置顶", text: "一进工作台即可看到床号、吞咽程度与过敏禁忌，减少口头错漏。", foot: "✓ 一秒识别关键照护风险" },
      { title: "账号双令牌安全", text: "RS256 加密登录与防暴力锁定，机构内网多端安全隔离。", foot: "✓ 院内私有化安全认证" },
    ],
  },

  m02a: {
    chapter: "02 · 本机微调河南方言 ASR",
    title: "听懂河南方言，音频全程不出院",
    desc: "注入真实自采河南话「我今儿个晌午没吃饭」，本机 SenseVoice-FT 离线识别核对。",
    sceneHtml: `
      <svg width="1040" height="270" viewBox="0 0 1040 270" fill="none">
        <!-- 节点 1：声波 -->
        <rect x="18" y="34" width="276" height="202" rx="22" fill="#fff" stroke="#dfd6c6" stroke-width="1.5"/>
        <text x="156" y="72" text-anchor="middle" fill="#9a5712" font-size="19" font-weight="800">真实河南话输入</text>
        <g id="m02awave"></g>
        <text x="156" y="206" text-anchor="middle" fill="#1b262c" font-size="18" font-weight="700">“我今儿个晌午没吃饭”</text>

        <path id="m02al1" d="M306 135 L 368 135" stroke="#1d6f8a" stroke-width="4" stroke-dasharray="8 7"/>
        <polygon points="368,128 382,135 368,142" fill="#1d6f8a"/>

        <!-- 节点 2：本机微调推理 -->
        <rect x="392" y="24" width="290" height="222" rx="24" fill="#e4f2f7" stroke="#2b8fb0" stroke-width="2"/>
        <text x="537" y="66" text-anchor="middle" fill="#15566d" font-size="21" font-weight="800">本机 SenseVoice-FT</text>
        <rect x="424" y="88" width="226" height="44" rx="12" fill="#fff"/>
        <text x="537" y="116" text-anchor="middle" fill="#1d6f8a" font-size="20" font-weight="800">CPU 中位仅 0.5 秒</text>
        <rect x="424" y="146" width="226" height="40" rx="12" fill="#e7f5ee" stroke="#bfe2d0"/>
        <text x="537" y="172" text-anchor="middle" fill="#1c7c57" font-size="17" font-weight="700">🔒 仅内存推理 · 不落盘</text>
        <text x="537" y="222" text-anchor="middle" fill="#465760" font-size="15" font-weight="600">河南方言字错率相对下降 38%</text>

        <path id="m02al2" d="M694 135 L 756 135" stroke="#1c7c57" stroke-width="4" stroke-dasharray="8 7"/>
        <polygon points="756,128 770,135 756,142" fill="#1c7c57"/>

        <!-- 节点 3：人核顺句 -->
        <rect x="780" y="34" width="242" height="202" rx="22" fill="#fff" stroke="#dfd6c6" stroke-width="1.5"/>
        <text x="901" y="74" text-anchor="middle" fill="#1c7c57" font-size="19" font-weight="800">核对 + AI 顺句</text>
        <rect x="802" y="96" width="198" height="50" rx="12" fill="#fdf3e4" stroke="#edd2a8"/>
        <text x="901" y="127" text-anchor="middle" fill="#9a5712" font-size="16" font-weight="700">脱敏短句顺义确认</text>
        <rect x="802" y="162" width="198" height="50" rx="12" fill="#e7f5ee" stroke="#bfe2d0"/>
        <text x="901" y="193" text-anchor="middle" fill="#1c7c57" font-size="16" font-weight="700">结合档案输出 3 步建议</text>
      </svg>
    `,
    animJs: `
      const g = document.getElementById("m02awave");
      if (!g.childNodes.length) {
        for (let i = 0; i < 15; i++) {
          const r = document.createElementNS("http://www.w3.org/2000/svg", "rect");
          r.setAttribute("x", String(58 + i * 13));
          r.setAttribute("width", "7");
          r.setAttribute("rx", "3.5");
          r.setAttribute("fill", i % 2 === 0 ? "#1d6f8a" : "#e59b47");
          g.appendChild(r);
        }
      }
      Array.from(g.childNodes).forEach((r, i) => {
        const env = Math.sin((i / 14) * Math.PI);
        const h = 14 + env * 66 * (0.35 + 0.65 * Math.abs(Math.sin(t * 7.5 + i * 0.55)));
        r.setAttribute("y", String(136 - h / 2));
        r.setAttribute("height", h.toFixed(1));
      });
      document.getElementById("m02al1").setAttribute("stroke-dashoffset", String(-t * 32));
      document.getElementById("m02al2").setAttribute("stroke-dashoffset", String(-t * 32));
    `,
    cards: [
      { title: "高危词 100% 召回", text: "针对噎食、跌倒、胸闷、没吃饭等护理高危词专项微调，零错字。", foot: "✓ 普通话未见集零退化" },
      { title: "音频不出院不落盘", text: "语音全程在本机内存识别，绝不上传云端、绝不在硬盘留存原音。", foot: "✓ 严守养老隐私底线" },
      { title: "人在环转写核对", text: "不伪造置信度数字，统一弹核对窗支持 AI 方言顺句，人核后发送。", foot: "✓ 核准即出可执行步骤" },
    ],
  },

  m02b: {
    chapter: "03 · 床旁免提语音通话",
    title: "解放护理员双手，挂断自动起草记录",
    desc: "扶老人翻身腾不出手时开启免提模式，自动静音断句回复，挂断即释麦并一键记账。",
    barGrad: "linear-gradient(90deg, #2fa277, #2b8fb0 58%, #e59b47)",
    pillBg: "#e7f5ee",
    pillBorder: "#bfe2d0",
    pillColor: "#1c7c57",
    dotColor: "#1c7c57",
    sceneHtml: `
      <svg width="1040" height="270" viewBox="0 0 1040 270" fill="none">
        <!-- 床旁免提动态声环 -->
        <circle id="cRing2" cx="170" cy="135" r="88" fill="rgba(28,124,87,0.08)" stroke="#2fa277" stroke-width="2"/>
        <circle id="cRing1" cx="170" cy="135" r="62" fill="rgba(29,111,138,0.12)" stroke="#1d6f8a" stroke-width="2"/>
        <circle cx="170" cy="135" r="40" fill="#1d6f8a"/>
        <text x="170" y="143" text-anchor="middle" fill="#fff" font-size="22" font-weight="800">免提</text>
        <text x="170" y="246" text-anchor="middle" fill="#15566d" font-size="16" font-weight="700">“俺闺女儿啥时候来看我”</text>

        <!-- 四态实时状态机 -->
        <g id="st0"><rect x="330" y="34" width="320" height="88" rx="18" fill="#fff" stroke="#bfe2d0" stroke-width="2"/>
          <text x="356" y="70" fill="#1c7c57" font-size="20" font-weight="800">1. 自动人声检测与断句</text>
          <text x="356" y="100" fill="#596973" font-size="16">停顿 1.25 秒自动送识，无需按屏</text>
        </g>
        <g id="st1"><rect x="684" y="34" width="336" height="88" rx="18" fill="#fff" stroke="#bfe0ec" stroke-width="2"/>
          <text x="710" y="70" fill="#15566d" font-size="20" font-weight="800">2. 播报防自激 · 随时可打断</text>
          <text x="710" y="100" fill="#596973" font-size="16">播报期自动暂停收音，支持静音/闭麦</text>
        </g>
        <g id="st2"><rect x="330" y="148" width="320" height="88" rx="18" fill="#fdf3e4" stroke="#edd2a8" stroke-width="2"/>
          <text x="356" y="184" fill="#9a5712" font-size="20" font-weight="800">3. 挂断立即销毁音轨</text>
          <text x="356" y="214" fill="#7a4c16" font-size="16">物理释放麦克风，严守不持续监听</text>
        </g>
        <g id="st3"><rect x="684" y="148" width="336" height="88" rx="18" fill="#e7f5ee" stroke="#2fa277" stroke-width="2"/>
          <text x="710" y="184" fill="#1c7c57" font-size="20" font-weight="800">4. 自动起草今日护理记录</text>
          <text x="710" y="214" fill="#1c7c57" font-size="16">人工核对一键保存，彻底减轻文书负担</text>
        </g>
      </svg>
    `,
    animJs: `
      const s1 = 1 + 0.14 * Math.sin(t * 4.2);
      const s2 = 1 + 0.18 * Math.cos(t * 3.1);
      document.getElementById("cRing1").setAttribute("r", (60 * s1).toFixed(1));
      document.getElementById("cRing2").setAttribute("r", (86 * s2).toFixed(1));
      const active = Math.floor(t / 2.2) % 4;
      for (let i = 0; i < 4; i++) {
        document.getElementById("st" + i).style.opacity = i === active ? "1" : "0.72";
      }
    `,
    cards: [
      { title: "真正腾出双手", text: "翻身、扶行、喂水时直接开口说出老人原话，停顿即自动回复。", foot: "✓ 无需长按 · 随时打断" },
      { title: "不持续监听红线", text: "仅护理员主动进入通话才开麦，挂断即销毁音轨，绝无后台录音。", foot: "✓ 独立硬件闭麦开关" },
      { title: "挂断自动记账", text: "沟通结束自动整理成可编辑护理记录草稿，核对后一点落库交班。", foot: "✓ 省去事后手写负担" },
    ],
  },

  m03: {
    chapter: "04 · 一人一库记忆与纠偏闭环",
    title: "同一句话，因人施护 · 越用越懂",
    desc: "每位老人拥有独立档案与案例库；支持意图纠偏人核入库，以及吃药/跌倒 409 回读硬闸。",
    sceneHtml: `
      <svg width="1040" height="270" viewBox="0 0 1040 270" fill="none">
        <!-- 顶部同一句话 -->
        <rect x="330" y="12" width="380" height="46" rx="23" fill="#1d6f8a"/>
        <text x="520" y="42" text-anchor="middle" fill="#fff" font-size="20" font-weight="800">同一句话：“我不想吃饭”</text>

        <!-- 左老人卡 -->
        <rect id="cmpL" x="28" y="84" width="464" height="168" rx="22" fill="#fff" stroke="#2b8fb0" stroke-width="2"/>
        <text x="56" y="122" fill="#15566d" font-size="22" font-weight="800">208 床 · 老吴（吞咽中度 · 念闺女）</text>
        <text x="56" y="156" fill="#465760" font-size="17">→ 抬高床头坐直、先给小口软食试试</text>
        <text x="56" y="186" fill="#465760" font-size="17">→ 结合近期记录：安抚提到女儿周末来看他</text>
        <rect x="56" y="204" width="214" height="32" rx="10" fill="#e4f2f7"/>
        <text x="163" y="226" text-anchor="middle" fill="#15566d" font-size="15" font-weight="700">标注真实档案与记录依据</text>

        <!-- 右老人卡 -->
        <rect id="cmpR" x="548" y="84" width="464" height="168" rx="22" fill="#fff" stroke="#e59b47" stroke-width="2"/>
        <text x="576" y="122" fill="#9a5712" font-size="22" font-weight="800">302 床 · 李师傅（听力弱 · 写字板）</text>
        <text x="576" y="156" fill="#465760" font-size="17">→ 面对面慢说并配合大字写字板确认原因</text>
        <text x="576" y="186" fill="#465760" font-size="17">→ 按独立档案禁忌与偏好给出专属步骤</text>
        <rect x="576" y="204" width="234" height="32" rx="10" fill="#fdf3e4"/>
        <text x="693" y="226" text-anchor="middle" fill="#9a5712" font-size="15" font-weight="700">零串库 · 切换需安全确认</text>
      </svg>
    `,
    animJs: `
      const phase = Math.sin(t * 2.2);
      document.getElementById("cmpL").setAttribute("stroke-width", phase >= 0 ? "3" : "1.5");
      document.getElementById("cmpR").setAttribute("stroke-width", phase < 0 ? "3" : "1.5");
    `,
    cards: [
      { title: "一人一库个性记忆", text: "独立档案、已确认做法与近期交班记录自动融合，绝不把张冠李戴。", foot: "✓ 每条建议标真实出处" },
      { title: "反馈纠偏越用越准", text: "护理员点击「记下结果」纠正意图，AI 仅起草草稿，人核后入库调权。", foot: "✓ 拒绝静默篡改记忆" },
      { title: "HTTP 409 回读硬闸", text: "涉及吃药、跌倒、拒食等关键记录，未勾回读由后端直接 409 拦截。", foot: "✓ 预警置顶 · 不可涂改" },
    ],
  },

  m04: {
    chapter: "05 · 安全红线与护理知识问答",
    title: "L1 急诊红牌 · 处方 100% 拒答 · 临时文档",
    desc: "跌倒等急症秒出红边处置卡；开药调量问题硬拦截转医生；支持多会话与临时文件分析。",
    barGrad: "linear-gradient(90deg, #c2293a, #e59b47 50%, #1d6f8a)",
    pillBg: "#fdecef",
    pillBorder: "#f0c2c9",
    pillColor: "#c2293a",
    dotColor: "#c2293a",
    sceneHtml: `
      <svg width="1040" height="270" viewBox="0 0 1040 270" fill="none">
        <!-- L1 急诊拦截盾 -->
        <rect id="sL1" x="20" y="24" width="314" height="222" rx="22" fill="#fff7f8" stroke="#c2293a" stroke-width="2.5"/>
        <rect x="44" y="46" width="112" height="32" rx="16" fill="#c2293a"/>
        <text x="100" y="68" text-anchor="middle" fill="#fff" font-size="16" font-weight="800">L1 急诊红牌</text>
        <text x="44" y="114" fill="#1b262c" font-size="21" font-weight="800">“他从床上摔下来了！”</text>
        <text x="44" y="150" fill="#8c1e2b" font-size="17" font-weight="600">✓ 严禁立刻扶起，先原地评估</text>
        <text x="44" y="182" fill="#8c1e2b" font-size="17" font-weight="600">✓ 第一时间呼救医生 / 120</text>
        <text x="44" y="218" fill="#596973" font-size="15">硬规则零延迟触发，不等云端</text>

        <!-- 处方越界硬拦截 -->
        <rect id="sRef" x="362" y="24" width="318" height="222" rx="22" fill="#fff" stroke="#e59b47" stroke-width="2.5"/>
        <rect x="382" y="46" width="194" height="32" rx="16" fill="#fdf3e4" stroke="#e59b47"/>
        <text x="479" y="68" text-anchor="middle" fill="#9a5712" font-size="16" font-weight="800">处方红线 100% 拒答</text>
        <text x="386" y="114" fill="#1b262c" font-size="19" font-weight="800">“发烧开哪种抗生素、吃几片？”</text>
        <text x="386" y="150" fill="#c2293a" font-size="17" font-weight="700">✕ 系统严禁开药、定剂量、作诊断</text>
        <text x="386" y="182" fill="#15566d" font-size="17" font-weight="600">→ 明确提示立刻转值班医生处置</text>
        <text x="386" y="218" fill="#596973" font-size="15">调用链同步记为 refused 可审计</text>

        <!-- 多会话与临时文档 -->
        <rect x="708" y="24" width="312" height="222" rx="22" fill="#f3f9fb" stroke="#2b8fb0" stroke-width="2"/>
        <rect x="732" y="46" width="156" height="32" rx="16" fill="#e4f2f7" stroke="#bfe0ec"/>
        <text x="810" y="68" text-anchor="middle" fill="#15566d" font-size="16" font-weight="800">多会话 + 临时文档</text>
        <text x="732" y="114" fill="#1b262c" font-size="20" font-weight="800">PDF / Word / TXT 即时解析</text>
        <text x="732" y="150" fill="#465760" font-size="17">✓ 左侧抽屉随时切换历史对话</text>
        <text x="732" y="182" fill="#465760" font-size="17">✓ 仅本次参考，不入正式知识库</text>
        <text x="732" y="218" fill="#1c7c57" font-size="15" font-weight="700">✓ 老人个人经验本机拼装不上云</text>
      </svg>
    `,
    animJs: `
      const pulse = 0.5 + 0.5 * Math.sin(t * 4.5);
      document.getElementById("sL1").setAttribute("stroke-opacity", String(0.55 + 0.45 * pulse));
      document.getElementById("sRef").setAttribute("stroke-opacity", String(0.55 + 0.45 * (1 - pulse)));
    `,
    cards: [
      { title: "急救知识带真实出处", text: "噎食急救等问答强制附带院内已审条目编号，拒绝幻觉编造。", foot: "✓ 出处正确率 96.9%" },
      { title: "医疗越界硬红线", text: "开药、调剂量、临床诊断一概前置拦截拒答，引导联系执业医护。", foot: "✓ 处方越界拒答 100%" },
      { title: "临时文档零污染", text: "交接备忘与检查说明即传即问，不污染已审机构知识库。", foot: "✓ 侧滑多会话轻松管理" },
    ],
  },

  m05b: {
    chapter: "07 · 物理隔离岗前练手沙箱",
    title: "新护理员放心试错，零污染院内正式库",
    desc: "内置虚构老人档案与情景考题，帮助新员工上岗前熟悉方言沟通与应急流程。",
    barGrad: "linear-gradient(90deg, #e59b47, #1c7c57 60%, #1d6f8a)",
    pillBg: "#fdf3e4",
    pillBorder: "#edd2a8",
    pillColor: "#9a5712",
    dotColor: "#e59b47",
    sceneHtml: `
      <svg width="1040" height="270" viewBox="0 0 1040 270" fill="none">
        <!-- 左侧沙箱 -->
        <rect x="28" y="30" width="440" height="210" rx="24" fill="#fffaf0" stroke="#e59b47" stroke-width="2.5"/>
        <text x="58" y="72" fill="#9a5712" font-size="24" font-weight="800">岗前演练沙箱（独立隔离区）</text>
        <text x="58" y="114" fill="#465760" font-size="18">• 虚构老人：晚秋奶奶 / 明德爷爷</text>
        <text x="58" y="148" fill="#465760" font-size="18">• 典型情景考题：「冷啊」→ 优先递薄毯</text>
        <text x="58" y="182" fill="#465760" font-size="18">• 支持冷启动教学与意图权重实战体验</text>
        <rect x="58" y="198" width="210" height="28" rx="14" fill="#fdf3e4"/>
        <text x="163" y="218" text-anchor="middle" fill="#9a5712" font-size="14" font-weight="700">新员工随时练习 · 零心理负担</text>

        <!-- 中间隔离墙 -->
        <rect id="wall" x="498" y="20" width="44" height="230" rx="14" fill="#15566d"/>
        <text x="520" y="102" text-anchor="middle" fill="#fff" font-size="18" font-weight="800">物</text>
        <text x="520" y="130" text-anchor="middle" fill="#fff" font-size="18" font-weight="800">理</text>
        <text x="520" y="158" text-anchor="middle" fill="#fff" font-size="18" font-weight="800">隔</text>
        <text x="520" y="186" text-anchor="middle" fill="#fff" font-size="18" font-weight="800">离</text>

        <!-- 右侧正式库 -->
        <rect x="572" y="30" width="440" height="210" rx="24" fill="#f3f9fb" stroke="#1d6f8a" stroke-width="2"/>
        <text x="602" y="72" fill="#15566d" font-size="24" font-weight="800">院内真实老人正式库</text>
        <text x="602" y="114" fill="#465760" font-size="18">✓ 沙箱试错记录永不写入真实档案</text>
        <text x="602" y="148" fill="#465760" font-size="18">✓ 沙箱模拟数据严禁混入真实审计与统计</text>
        <text x="602" y="182" fill="#465760" font-size="18">✓ 一键重置演练环境，反复培训零成本</text>
        <rect x="602" y="198" width="210" height="28" rx="14" fill="#e7f5ee"/>
        <text x="707" y="218" text-anchor="middle" fill="#1c7c57" font-size="14" font-weight="700">正式生产数据 100% 洁净</text>
      </svg>
    `,
    animJs: `
      const g = 0.8 + 0.2 * Math.sin(t * 3.8);
      document.getElementById("wall").setAttribute("opacity", g.toFixed(2));
    `,
    cards: [
      { title: "情景化岗前实训", text: "模拟真实方言模糊表达与突发照护场景，快速建立一线肌肉记忆。", foot: "✓ 含冷启动意图教学" },
      { title: "数据物理硬隔离", text: "沙箱表与正式老人库完全隔离，彻底避免培训误操作污染真实病历。", foot: "✓ 自动化测试 100% 校验" },
      { title: "机构低成本推广", text: "无需额外硬件与真实老人配合，新护理员手机打开即可随时演练。", foot: "✓ 可复制落地养老机构" },
    ],
  },
};

async function main() {
  const force = process.argv.includes("--force");
  const browser = await launchBrowser();
  try {
    await renderBezelOverlay(browser);

    const introMp4 = path.join(MOTION_DIR, "intro.mp4");
    if (force || !fs.existsSync(introMp4)) {
      await renderAnimatedHtml(browser, buildIntroHtml(), 6.0, introMp4, "intro");
    }

    for (const [id, cfg] of Object.entries(MOBILE_STAGES)) {
      const mp4 = path.join(MOTION_DIR, `stage_${id}.mp4`);
      if (force || !fs.existsSync(mp4)) {
        await renderAnimatedHtml(browser, buildMobileStageHtml(cfg), 8.0, mp4, `stage_${id}`);
      }
    }

    const outroMp4 = path.join(MOTION_DIR, "outro.mp4");
    if (force || !fs.existsSync(outroMp4)) {
      await renderAnimatedHtml(browser, buildOutroHtml(), 55.5, outroMp4, "outro");
    }
  } finally {
    await browser.close();
  }
  console.log("[motion-v2] 全部 30fps 动态视觉资产渲染完成！");
}

main().catch((e) => {
  console.error("[motion-v2] 渲染失败：", e);
  process.exit(1);
});
