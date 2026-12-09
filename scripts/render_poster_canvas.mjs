/**
 * 智语 v2 · canvas-design「Tactile Acoustics」博物馆级项目海报生成器
 * 输出：
 *   - dist/02-智语AI暖伴-项目海报.png  (2400×3394 超清打印级)
 *   - dist/02-智语AI暖伴-项目海报.pdf  (A2 420mm×594mm 矢量无损印刷级 PDF)
 *   - poster/zhiyu-poster-v2.png       (同步备份)
 */
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { chromium } from "playwright";

const ROOT = process.cwd();
const FONTS_DIR = path.join(ROOT, ".agent", "skills", "canvas-design", "canvas-fonts");
const OUT_PNG = path.join(ROOT, "dist", "02-智语AI暖伴-项目海报.png");
const OUT_PDF = path.join(ROOT, "dist", "02-智语AI暖伴-项目海报.pdf");
const BACKUP_PNG = path.join(ROOT, "poster", "zhiyu-poster-v2.png");

function fontUrl(name) {
  return pathToFileURL(path.join(FONTS_DIR, name)).href;
}

/** 数学生成博物馆级同心谐波声纹图谱 + 天文仪刻度保护边界 SVG */
function buildAcousticAtlasSvg() {
  const W = 1200;
  const H = 1200;
  const cx = 600;
  const cy = 600;
  const parts = [];

  // 1. 极细极坐标辅助径线（每 15 度一条，克制隐约）
  for (let deg = 0; deg < 360; deg += 15) {
    const rad = (deg * Math.PI) / 180;
    const x1 = cx + Math.cos(rad) * 112;
    const y1 = cy + Math.sin(rad) * 112;
    const x2 = cx + Math.cos(rad) * 518;
    const y2 = cy + Math.sin(rad) * 518;
    const major = deg % 45 === 0;
    parts.push(
      `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" ` +
      `stroke="#17586E" stroke-opacity="${major ? "0.14" : "0.06"}" stroke-width="${major ? "1.1" : "0.7"}" />`
    );
  }

  // 2. 28 层同心谐波方言声波等高线（内暖杏金过渡至外窑变青蓝）
  const rings = 28;
  for (let i = 0; i < rings; i++) {
    const u = i / (rings - 1); // 0..1
    const baseR = 92 + u * 356;
    const amp = (14 + 26 * Math.sin(u * Math.PI)) * (1 - 0.18 * u);
    const phase = i * 0.24;
    const pts = [];
    const steps = 240;
    for (let s = 0; s <= steps; s++) {
      const a = (s / steps) * Math.PI * 2;
      // 模拟真实人声多谐波共振包络（平滑有机，非机械锯齿）
      const mod =
        0.52 * Math.sin(3 * a + phase) +
        0.31 * Math.cos(5 * a - phase * 0.7) +
        0.17 * Math.sin(8 * a + phase * 1.3);
      const r = baseR + amp * mod;
      const x = cx + Math.cos(a) * r;
      const y = cy + Math.sin(a) * r;
      pts.push(`${s === 0 ? "M" : "L"}${x.toFixed(2)},${y.toFixed(2)}`);
    }
    const isWarm = i < 9 || i === 15 || i === 22;
    const color = isWarm ? "#D47E2C" : "#17586E";
    const opacity = isWarm ? (0.24 + 0.34 * (1 - u)).toFixed(3) : (0.14 + 0.42 * Math.sin(u * Math.PI)).toFixed(3);
    const sw = (i === 5 || i === 15 || i === 24) ? "1.7" : "1.05";
    parts.push(`<path d="${pts.join(" ")} Z" fill="none" stroke="${color}" stroke-opacity="${opacity}" stroke-width="${sw}" />`);
  }

  // 3. 中央核心声纹圆徽（极简陶瓷釉质核，内藏抽象三柱声波）
  parts.push(`<circle cx="${cx}" cy="${cy}" r="74" fill="#F5F0E6" stroke="#17586E" stroke-width="1.6" stroke-opacity="0.75"/>`);
  parts.push(`<circle cx="${cx}" cy="${cy}" r="62" fill="#17586E"/>`);
  parts.push(`<rect x="${cx - 19}" y="${cy - 12}" width="6.5" height="24" rx="3.25" fill="#F5F0E6" opacity="0.88"/>`);
  parts.push(`<rect x="${cx - 3.25}" y="${cy - 24}" width="6.5" height="48" rx="3.25" fill="#FFFFFF"/>`);
  parts.push(`<rect x="${cx + 12.5}" y="${cy - 15}" width="6.5" height="30" rx="3.25" fill="#E8A252"/>`);
  parts.push(`<circle cx="${cx + 36}" cy="${cy - 34}" r="6.5" fill="#D47E2C" stroke="#F5F0E6" stroke-width="2.5"/>`);

  // 4. 外围「院内私有化与安全红线」双细线精密刻度子午环（r = 492 & r = 518）
  parts.push(`<circle cx="${cx}" cy="${cy}" r="492" fill="none" stroke="#17586E" stroke-width="1.4" stroke-opacity="0.58"/>`);
  parts.push(`<circle cx="${cx}" cy="${cy}" r="518" fill="none" stroke="#17586E" stroke-width="0.9" stroke-opacity="0.34" stroke-dasharray="3 5"/>`);

  for (let deg = 0; deg < 360; deg += 3) {
    const rad = (deg * Math.PI) / 180;
    const isMajor = deg % 30 === 0;
    const isMid = deg % 15 === 0;
    const r0 = 492;
    const r1 = isMajor ? 512 : isMid ? 504 : 499;
    const x0 = cx + Math.cos(rad) * r0;
    const y0 = cy + Math.sin(rad) * r0;
    const x1 = cx + Math.cos(rad) * r1;
    const y1 = cy + Math.sin(rad) * r1;
    parts.push(
      `<line x1="${x0.toFixed(1)}" y1="${y0.toFixed(1)}" x2="${x1.toFixed(1)}" y2="${y1.toFixed(1)}" ` +
      `stroke="#17586E" stroke-opacity="${isMajor ? "0.65" : "0.28"}" stroke-width="${isMajor ? "1.4" : "0.8"}" />`
    );
  }

  // 5. 一道克制精准的「朱砂安全红线弧」（L1 急诊 / 处方 100% 拒答阈，292°–338°）
  const arcStart = (292 * Math.PI) / 180;
  const arcEnd = (338 * Math.PI) / 180;
  const ax0 = cx + Math.cos(arcStart) * 518;
  const ay0 = cy + Math.sin(arcStart) * 518;
  const ax1 = cx + Math.cos(arcEnd) * 518;
  const ay1 = cy + Math.sin(arcEnd) * 518;
  parts.push(`<path d="M${ax0.toFixed(1)},${ay0.toFixed(1)} A518,518 0 0,1 ${ax1.toFixed(1)},${ay1.toFixed(1)}" fill="none" stroke="#B82B3A" stroke-width="3.6" stroke-linecap="round"/>`);

  // 6. 三个轨道精密共振节点（代表三大支柱，不喧宾夺主）
  const nodes = [
    { deg: 215, color: "#17586E", r: 7.5 },
    { deg: 35, color: "#D47E2C", r: 7.5 },
    { deg: 315, color: "#B82B3A", r: 7.5 },
  ];
  for (const n of nodes) {
    const rad = (n.deg * Math.PI) / 180;
    const nx = cx + Math.cos(rad) * 492;
    const ny = cy + Math.sin(rad) * 492;
    parts.push(`<circle cx="${nx.toFixed(1)}" cy="${ny.toFixed(1)}" r="${n.r + 7}" fill="#F5F0E6" stroke="${n.color}" stroke-width="1.2" stroke-opacity="0.5"/>`);
    parts.push(`<circle cx="${nx.toFixed(1)}" cy="${ny.toFixed(1)}" r="${n.r}" fill="${n.color}"/>`);
  }

  return `<svg class="atlas-svg" viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">${parts.join("")}</svg>`;
}

function buildHtml() {
  return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  @font-face { font-family: 'EditorialSerif'; src: url('${fontUrl("IBMPlexSerif-Regular.ttf")}'); font-weight: 400; font-style: normal; }
  @font-face { font-family: 'EditorialSerif'; src: url('${fontUrl("CrimsonPro-Italic.ttf")}'); font-weight: 400; font-style: italic; }
  @font-face { font-family: 'InstrumentSans'; src: url('${fontUrl("InstrumentSans-Regular.ttf")}'); font-weight: 400; }
  @font-face { font-family: 'InstrumentSans'; src: url('${fontUrl("InstrumentSans-Bold.ttf")}'); font-weight: 700; }
  @font-face { font-family: 'GeistMono'; src: url('${fontUrl("GeistMono-Regular.ttf")}'); font-weight: 400; }
  @font-face { font-family: 'GeistMono'; src: url('${fontUrl("GeistMono-Bold.ttf")}'); font-weight: 700; }

  @page { size: 1200px 1697px; margin: 0; }
  * { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    width: 1200px;
    height: 1697px;
    overflow: hidden;
    position: relative;
    background:
      radial-gradient(640px 540px at 16% 18%, rgba(212, 126, 44, 0.085), transparent 72%),
      radial-gradient(700px 640px at 86% 74%, rgba(23, 88, 110, 0.08), transparent 72%),
      radial-gradient(rgba(27, 38, 44, 0.036) 0.9px, transparent 0.9px),
      #F5F0E6;
    background-size: auto, auto, 18px 18px, auto;
    color: #1A262B;
    font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans SC", sans-serif;
    -webkit-font-smoothing: antialiased;
  }

  /* 博物馆图版外框与四角精密对位十字标 */
  .frame {
    position: absolute;
    inset: 46px;
    border: 1px solid rgba(23, 88, 110, 0.24);
    pointer-events: none;
  }
  .cross {
    position: absolute;
    width: 18px;
    height: 18px;
  }
  .cross::before, .cross::after {
    content: "";
    position: absolute;
    background: rgba(23, 88, 110, 0.55);
  }
  .cross::before { left: 8.5px; top: 0; width: 1px; height: 18px; }
  .cross::after  { top: 8.5px; left: 0; height: 1px; width: 18px; }
  .c-tl { top: 37px; left: 37px; }
  .c-tr { top: 37px; right: 37px; }
  .c-bl { bottom: 37px; left: 37px; }
  .c-br { bottom: 37px; right: 37px; }

  /* 顶部图版标头（克制瑞士网格） */
  .header {
    position: absolute;
    top: 74px;
    left: 84px;
    right: 84px;
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    padding-bottom: 18px;
    border-bottom: 1px solid rgba(23, 88, 110, 0.22);
    font-family: 'GeistMono', monospace;
    font-size: 13px;
    letter-spacing: 0.14em;
    color: #465760;
    text-transform: uppercase;
  }
  .header .accent { color: #17586E; font-weight: 700; }
  .header .track {
    font-family: "Microsoft YaHei", sans-serif;
    letter-spacing: 0.18em;
    font-size: 13px;
    font-weight: 700;
    color: #9A5712;
  }

  /* 中央核心博物馆级声纹图谱舞台（约占画布 58% 高度，充沛留白） */
  .atlas-stage {
    position: absolute;
    top: 158px;
    left: 110px;
    width: 980px;
    height: 980px;
    display: grid;
    place-items: center;
  }
  .atlas-svg {
    width: 920px;
    height: 920px;
    display: block;
  }

  /* 三个克制的科学图版边注（绝不与圆环重叠，留足呼吸空间） */
  .callout {
    position: absolute;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .callout .idx {
    font-family: 'GeistMono', monospace;
    font-size: 11.5px;
    letter-spacing: 0.16em;
    color: #17586E;
    font-weight: 700;
  }
  .callout .zh {
    font-size: 15px;
    font-weight: 700;
    color: #1A262B;
    letter-spacing: 0.06em;
  }
  .callout .note {
    font-family: 'GeistMono', "Microsoft YaHei", sans-serif;
    font-size: 12px;
    color: #5A6B74;
  }
  .co-1 { top: 214px; left: 84px; }
  .co-2 { top: 214px; right: 84px; text-align: right; }
  .co-2 .idx { color: #B82B3A; }
  .co-3 { top: 1030px; right: 84px; text-align: right; }
  .co-3 .idx { color: #9A5712; }
  .co-4 { top: 1030px; left: 84px; }
  .co-4 .idx { color: #1C7C57; }

  /* 下半区：雕塑感主标题 + 极简人文副题 */
  .title-block {
    position: absolute;
    top: 1168px;
    left: 84px;
    right: 84px;
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    padding-bottom: 34px;
    border-bottom: 1.5px solid #17586E;
  }
  .wordmark {
    display: flex;
    align-items: baseline;
    gap: 20px;
  }
  .wordmark h1 {
    font-family: "STSong", "Songti SC", "SimSun", "Microsoft YaHei", serif;
    font-size: 126px;
    font-weight: 700;
    line-height: 0.96;
    letter-spacing: 0.08em;
    color: #162329;
  }
  .wordmark .ver {
    font-family: 'EditorialSerif', serif;
    font-style: italic;
    font-size: 56px;
    color: #D47E2C;
    letter-spacing: 0.02em;
  }
  .tagline-col {
    text-align: right;
    max-width: 600px;
    padding-bottom: 10px;
  }
  .tagline-en {
    font-family: 'EditorialSerif', serif;
    font-style: italic;
    font-size: 24px;
    color: #17586E;
    letter-spacing: 0.02em;
    white-space: nowrap;
    margin-bottom: 12px;
  }
  .tagline-zh {
    font-size: 20px;
    font-weight: 600;
    color: #2E3F47;
    letter-spacing: 0.10em;
    line-height: 1.55;
  }
  .tagline-sub {
    margin-top: 8px;
    font-size: 14px;
    color: #5C6D76;
    letter-spacing: 0.08em;
  }

  /* 底部四栏精密实测标本栏（纯克制数据，零啰嗦段落） */
  .specimens {
    position: absolute;
    top: 1368px;
    left: 84px;
    right: 84px;
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 0;
  }
  .sp {
    padding: 4px 22px 4px 0;
    border-right: 1px solid rgba(23, 88, 110, 0.2);
    padding-left: 22px;
  }
  .sp:first-child { padding-left: 0; }
  .sp:last-child { border-right: 0; padding-right: 0; }
  .sp .k {
    font-family: 'GeistMono', monospace;
    font-size: 11.5px;
    letter-spacing: 0.14em;
    color: #61717B;
    margin-bottom: 10px;
  }
  .sp .v {
    font-family: 'InstrumentSans', "Microsoft YaHei", sans-serif;
    font-size: 32px;
    font-weight: 700;
    color: #17586E;
    line-height: 1.15;
    margin-bottom: 8px;
    letter-spacing: -0.01em;
  }
  .sp.warm .v { color: #9A5712; }
  .sp.red .v { color: #B82B3A; }
  .sp .d {
    font-size: 13px;
    color: #4D5E67;
    line-height: 1.5;
  }

  /* 底部极细落款 */
  .colophon {
    position: absolute;
    bottom: 72px;
    left: 84px;
    right: 84px;
    padding-top: 16px;
    border-top: 1px solid rgba(23, 88, 110, 0.18);
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-family: 'GeistMono', "Microsoft YaHei", sans-serif;
    font-size: 12px;
    letter-spacing: 0.10em;
    color: #63737C;
  }
</style>
</head>
<body>
  <div class="frame"></div>
  <div class="cross c-tl"></div>
  <div class="cross c-tr"></div>
  <div class="cross c-bl"></div>
  <div class="cross c-br"></div>

  <header class="header">
    <span class="accent">PLATE 02 · ZHIYU ACOUSTIC ATLAS</span>
    <span class="track">数智金水 · 青年黑客松 · 赛道二「AI 暖伴」</span>
    <span>INTRANET · 2026</span>
  </header>

  <section class="atlas-stage">
    ${buildAcousticAtlasSvg()}
  </section>

  <aside class="callout co-1">
    <span class="idx">01 / LOCAL DIALECT ENGINE</span>
    <span class="zh">本机河南方言微调</span>
    <span class="note">SenseVoice-FT · 音频不出院不落盘</span>
  </aside>

  <aside class="callout co-2">
    <span class="idx">02 / SAFETY THRESHOLD</span>
    <span class="zh">L1 急诊与处方红线</span>
    <span class="note">越界 100% 拒答 · 409 回读硬闸</span>
  </aside>

  <aside class="callout co-3">
    <span class="idx">03 / PERSONAL MEMORY</span>
    <span class="zh">一人一库 · 纠偏闭环</span>
    <span class="note">人核入库调权 · 越用越懂老人</span>
  </aside>

  <aside class="callout co-4">
    <span class="idx">04 / HANDS-FREE CARE</span>
    <span class="zh">床旁免提语音通话</span>
    <span class="note">自动断句播报 · 挂断自动起草记录</span>
  </aside>

  <section class="title-block">
    <div class="wordmark">
      <h1>智语</h1>
      <span class="ver">v2</span>
    </div>
    <div class="tagline-col">
      <div class="tagline-en">Listening with Warmth, Guarded by Discipline</div>
      <div class="tagline-zh">听懂河南方言 · 记住每位老人 · 守住安全红线</div>
      <div class="tagline-sub">养老机构内网私有化护理员沟通辅助语音智能体</div>
    </div>
  </section>

  <section class="specimens">
    <div class="sp">
      <div class="k">01 / HENAN ASR</div>
      <div class="v">-38% CER</div>
      <div class="d">河南方言字错率相对下降<br/>CPU 离线推理中位 0.5 秒</div>
    </div>
    <div class="sp warm">
      <div class="k">02 / HIGH-RISK</div>
      <div class="v">100% 召回</div>
      <div class="d">高危护理词基准零错字<br/>普通话未见集零退化</div>
    </div>
    <div class="sp red">
      <div class="k">03 / RAG &amp; GUARD</div>
      <div class="v">88.0% 回归</div>
      <div class="d">本地知识检索 23ms<br/>出处 96.9% · 处方全拒答</div>
    </div>
    <div class="sp">
      <div class="k">04 / VERIFIED</div>
      <div class="v">356 项全绿</div>
      <div class="d">自动化测试与 8 条红线<br/>19/19 适老无障碍达标</div>
    </div>
  </section>

  <footer class="colophon">
    <span>LOCAL-FIRST · HUMAN-IN-THE-LOOP · ZERO CONTINUOUS LISTENING</span>
    <span>老人零操作 · 护理员双手解放 · 严守不诊断不考核底线</span>
  </footer>
</body>
</html>`;
}

async function main() {
  fs.mkdirSync(path.dirname(OUT_PNG), { recursive: true });
  fs.mkdirSync(path.dirname(BACKUP_PNG), { recursive: true });

  let browser;
  for (const ch of ["chrome", "msedge"]) {
    try { browser = await chromium.launch({ channel: ch, headless: true }); break; } catch {}
  }
  if (!browser) browser = await chromium.launch({ headless: true });

  try {
    const page = await browser.newPage({ viewport: { width: 1200, height: 1697 }, deviceScaleFactor: 2 });
    await page.setContent(buildHtml(), { waitUntil: "networkidle" });
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: OUT_PNG, fullPage: true });
    fs.copyFileSync(OUT_PNG, BACKUP_PNG);
    await page.pdf({
      path: OUT_PDF,
      width: "1200px",
      height: "1697px",
      printBackground: true,
      margin: { top: 0, right: 0, bottom: 0, left: 0 },
    });
    console.log("[poster] 已生成:", OUT_PNG, "与", OUT_PDF);
  } finally {
    await browser.close();
  }
}

main().catch((e) => { console.error(e); process.exit(1); });
