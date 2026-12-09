"use client";

/**
 * 智语 · 现代医养清爽科技蓝纯矢量插画集（零外链、0ms 加载）。
 * 色板锚定：冰蓝白 #f4f8fd、科技深蓝 #1558c0、清透天蓝 #0ea5e9、医养翡翠绿 #047857。
 */

/** 登录页品牌主视觉：声波从左侧方言轻语流向右侧清晰护理步骤卡片。 */
export function IllustLoginHero({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 420 148"
      fill="none"
      className={className}
      aria-hidden="true"
      style={{ width: "100%", height: "auto", display: "block" }}
    >
      <defs>
        <linearGradient id="lh-bg" x1="0" y1="0" x2="420" y2="148" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#eff6ff" />
          <stop offset="55%" stopColor="#f8fbff" />
          <stop offset="100%" stopColor="#e0f2fe" />
        </linearGradient>
        <linearGradient id="lh-wave" x1="110" y1="74" x2="256" y2="74" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0ea5e9" />
          <stop offset="100%" stopColor="#1558c0" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="418" height="146" rx="18" fill="url(#lh-bg)" stroke="#bfdbfe" strokeWidth="1.2" />
      <circle cx="62" cy="40" r="46" fill="#bae6fd" fillOpacity="0.4" />
      <circle cx="364" cy="112" r="54" fill="#dbeafe" fillOpacity="0.55" />

      {/* 左侧：老人方言语音输入气泡 */}
      <g>
        <rect x="24" y="34" width="106" height="58" rx="15" fill="#ffffff" stroke="#bfdbfe" strokeWidth="1.2" />
        <circle cx="44" cy="56" r="10" fill="#dbeafe" />
        <circle cx="44" cy="53.5" r="3.6" fill="#1558c0" />
        <path d="M38 63c1.2-3 3.4-4.2 6-4.2s4.8 1.2 6 4.2" stroke="#1558c0" strokeWidth="1.6" strokeLinecap="round" />
        <rect x="61" y="49" width="54" height="6" rx="3" fill="#93c5fd" />
        <rect x="61" y="61" width="38" height="6" rx="3" fill="#dbeafe" />
        <text x="34" y="83" fill="#104299" fontSize="9.8" fontWeight="700">方言原话 · 音频不出院</text>
      </g>

      {/* 中间：科技蓝声波桥梁 */}
      <g>
        <path d="M136 63 C162 63, 168 48, 192 63 C214 77, 224 63, 248 63" stroke="url(#lh-wave)" strokeWidth="2.4" strokeLinecap="round" />
        <rect x="158" y="54" width="3.5" height="18" rx="1.75" fill="#38bdf8" />
        <rect x="167" y="46" width="3.5" height="34" rx="1.75" fill="#0ea5e9" />
        <rect x="176" y="51" width="3.5" height="24" rx="1.75" fill="#2563eb" />
        <rect x="185" y="43" width="3.5" height="40" rx="1.75" fill="#1558c0" />
        <rect x="194" y="50" width="3.5" height="26" rx="1.75" fill="#1d4ed8" />
        <rect x="203" y="55" width="3.5" height="16" rx="1.75" fill="#0ea5e9" fillOpacity="0.7" />
        <circle cx="238" cy="63" r="4" fill="#1558c0" />
      </g>

      {/* 右侧：清晰护理动作与依据卡 */}
      <g>
        <rect x="252" y="24" width="144" height="100" rx="15" fill="#ffffff" stroke="#bfdbfe" strokeWidth="1.3" />
        <rect x="266" y="38" width="54" height="16" rx="8" fill="#eaf3ff" />
        <circle cx="275" cy="46" r="3" fill="#1558c0" />
        <text x="282" y="49.5" fill="#104299" fontSize="9.5" fontWeight="700">立刻可做</text>

        <circle cx="272" cy="70" r="5" fill="#1558c0" />
        <path d="M270 70l1.5 1.5 3-3" stroke="#fff" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
        <rect x="283" y="66.5" width="96" height="7" rx="3.5" fill="#dbeafe" />

        <circle cx="272" cy="88" r="5" fill="#047857" />
        <path d="M270 88l1.5 1.5 3-3" stroke="#fff" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
        <rect x="283" y="84.5" width="78" height="7" rx="3.5" fill="#d1fae5" />

        <rect x="266" y="103" width="116" height="12" rx="6" fill="#f4f8fd" />
        <text x="274" y="112" fill="#4e5f75" fontSize="9">依据：302 档案 · 已核实做法</text>
      </g>
    </svg>
  );
}

/** 卡片右上角淡雅科技蓝声波装饰底纹（移动端欢迎卡 & 管理台横幅共用）。 */
export function IllustWelcomeWave({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 220 110" fill="none" className={className} aria-hidden="true">
      <circle cx="174" cy="24" r="46" fill="#bae6fd" fillOpacity="0.34" />
      <circle cx="122" cy="14" r="26" fill="#dbeafe" fillOpacity="0.42" />
      <path
        d="M36 74 C72 48, 106 88, 142 56 C168 32, 194 42, 218 28"
        stroke="#1558c0"
        strokeOpacity="0.18"
        strokeWidth="2.2"
        strokeLinecap="round"
      />
      <path
        d="M58 88 C94 64, 128 96, 166 66 C188 48, 206 54, 222 46"
        stroke="#0ea5e9"
        strokeOpacity="0.25"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
      <circle cx="142" cy="56" r="3.5" fill="#1558c0" fillOpacity="0.35" />
      <circle cx="182" cy="34" r="2.8" fill="#0ea5e9" fillOpacity="0.48" />
    </svg>
  );
}

/** 空态插画：护理问答空状态。 */
export function IllustEmptyQa({ size = 88 }: { size?: number }) {
  return (
    <svg width={size} height={Math.round(size * 0.82)} viewBox="0 0 110 90" fill="none" aria-hidden="true">
      <circle cx="55" cy="46" r="34" fill="#eaf3ff" />
      <circle cx="80" cy="28" r="14" fill="#e0f2fe" />
      <rect x="24" y="24" width="48" height="44" rx="10" fill="#ffffff" stroke="#bfdbfe" strokeWidth="1.6" />
      <path d="M35 37h26M35 45h22M35 53h15" stroke="#1558c0" strokeOpacity="0.55" strokeWidth="2.2" strokeLinecap="round" />
      <path
        d="M54 44c0-3.3 2.7-6 6-6h22c3.3 0 6 2.7 6 6v12c0 3.3-2.7 6-6 6H68l-6.5 5c-.7.5-1.5 0-1.5-.8V62h0c-3.3 0-6-2.7-6-6V44Z"
        fill="#1558c0"
      />
      <circle cx="67" cy="50" r="2" fill="#fff" />
      <circle cx="73" cy="50" r="2" fill="#fff" />
      <circle cx="79" cy="50" r="2" fill="#38bdf8" />
    </svg>
  );
}

/** 空态插画：暂无记录。 */
export function IllustEmptyRecords({ size = 84 }: { size?: number }) {
  return (
    <svg width={size} height={Math.round(size * 0.82)} viewBox="0 0 110 90" fill="none" aria-hidden="true">
      <circle cx="54" cy="46" r="34" fill="#eaf3ff" />
      <rect x="30" y="18" width="46" height="56" rx="11" fill="#ffffff" stroke="#bfdbfe" strokeWidth="1.6" />
      <rect x="43" y="13" width="20" height="9" rx="4.5" fill="#93c5fd" />
      <path d="M40 36h26M40 46h22M40 56h14" stroke="#64748b" strokeOpacity="0.55" strokeWidth="2.2" strokeLinecap="round" />
      <circle cx="78" cy="60" r="13" fill="#dbeafe" stroke="#ffffff" strokeWidth="2.5" />
      <path d="M74 63l7.5-7.5 3 3-7.5 7.5-3.6.6.6-3.6Z" fill="#1558c0" />
    </svg>
  );
}

/** 空态插画：待复核已清空 / 一切就绪。 */
export function IllustAllClear({ size = 84 }: { size?: number }) {
  return (
    <svg width={size} height={Math.round(size * 0.82)} viewBox="0 0 110 90" fill="none" aria-hidden="true">
      <circle cx="55" cy="45" r="34" fill="#ecfdf5" />
      <circle cx="84" cy="24" r="10" fill="#dbeafe" />
      <path
        d="M55 17L78 26.5V43.5C78 58.5 68 68.8 55 75C42 68.8 32 58.5 32 43.5V26.5L55 17Z"
        fill="#ffffff"
        stroke="#047857"
        strokeWidth="2"
      />
      <path d="M46 46.5L52.5 53L65.5 39" stroke="#047857" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="29" cy="26" r="3.5" fill="#0ea5e9" />
    </svg>
  );
}
