// 双色（Duotone）圆头线性图标集 + 智语品牌图形 Logo：
// currentColor 描边配合 14% 柔和底填，兼具医疗专业感与人文温润质感。
type P = { size?: number; className?: string };

const base = (size: number, className?: string) => ({
  width: size,
  height: size,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.75,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  className,
  "aria-hidden": true,
});

/** 智语专属图形徽标：清透科技蓝底 + 对话气泡 + 声波律动 + 医养安全绿点。 */
export const BrandLogo = ({ size = 36, className }: P) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 40 40"
    fill="none"
    className={className}
    aria-hidden="true"
  >
    <defs>
      <linearGradient id="zy-logo-bg" x1="4" y1="3" x2="36" y2="38" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#0ea5e9" />
        <stop offset="55%" stopColor="#1d6fe8" />
        <stop offset="100%" stopColor="#1558c0" />
      </linearGradient>
    </defs>
    <rect x="2" y="2" width="36" height="36" rx="11" fill="url(#zy-logo-bg)" />
    <rect x="2.6" y="2.6" width="34.8" height="34.8" rx="10.4" stroke="#ffffff" strokeOpacity="0.25" strokeWidth="1.2" />
    {/* 温和对话气泡主体 */}
    <path
      d="M10.5 14.5C10.5 11.46 12.96 9 16 9H24C27.04 9 29.5 11.46 29.5 14.5V20.5C29.5 23.54 27.04 26 24 26H17.2L12.3 29.8C11.55 30.38 10.5 29.85 10.5 28.9V14.5Z"
      fill="#ffffff"
      fillOpacity="0.96"
    />
    {/* 声波律动三柱（听懂老人每一句话） */}
    <rect x="15.2" y="15.8" width="2.4" height="5.4" rx="1.2" fill="#1558c0" />
    <rect x="19.1" y="13.2" width="2.4" height="9.6" rx="1.2" fill="#1558c0" />
    <rect x="23.0" y="15.2" width="2.4" height="6.2" rx="1.2" fill="#0ea5e9" />
    {/* 医养安全守护点 */}
    <circle cx="29.8" cy="10.4" r="3.4" fill="#34d399" stroke="#1558c0" strokeWidth="1.4" />
  </svg>
);

export const IconChat = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path
      d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7a2.5 2.5 0 0 1-2.5 2.5H9l-4.2 3.4c-.4.3-.8 0-.8-.4V6.5Z"
      fill="currentColor"
      fillOpacity=".13"
    />
    <path d="M8.5 9h7M8.5 12h4.5" />
  </svg>
);

export const IconPen = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path d="m14.5 5.5 4 4L8 20l-4.6 1 1-4.6L14.5 5.5Z" fill="currentColor" fillOpacity=".13" />
    <path d="m12.8 7.2 4 4" />
    <path d="M4 21h16" opacity=".45" />
  </svg>
);

export const IconHands = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M7 11V6.2a1.6 1.6 0 0 1 3.2 0V10" />
    <path d="M10.2 10V4.8a1.6 1.6 0 0 1 3.2 0V10" />
    <path
      d="M13.4 10V6a1.6 1.6 0 0 1 3.2 0v6.5c0 4-2.6 7-6.4 7-3.2 0-4.6-1.6-6.4-4.6L2.6 12.6c-.5-.8.1-1.8 1-1.8.6 0 1.1.3 1.4.8L7 14"
      fill="currentColor"
      fillOpacity=".11"
    />
  </svg>
);

export const IconShield = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M12 3.2 19 6v5.1c0 4.3-2.9 7.4-7 9.7-4.1-2.3-7-5.4-7-9.7V6l7-2.8Z" fill="currentColor" fillOpacity=".13" />
    <path d="m9 11.6 2.2 2.2 4-4.2" />
  </svg>
);

export const IconUsers = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <circle cx="9" cy="8" r="3.2" fill="currentColor" fillOpacity=".15" />
    <path d="M3.5 19c.6-3.2 2.7-5 5.5-5s4.9 1.8 5.5 5" fill="currentColor" fillOpacity=".1" />
    <path d="M15.5 5.4a3.2 3.2 0 0 1 0 5.9M17.5 14.4c1.6.7 2.6 2.2 3 4.6" />
  </svg>
);

export const IconFolder = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path
      d="M3.5 7A2.5 2.5 0 0 1 6 4.5h4l2 2.5h6A2.5 2.5 0 0 1 20.5 9.5v7A2.5 2.5 0 0 1 18 19H6a2.5 2.5 0 0 1-2.5-2.5V7Z"
      fill="currentColor"
      fillOpacity=".13"
    />
    <path d="M8 13h8" opacity=".55" />
  </svg>
);

export const IconBadge = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <circle cx="12" cy="10" r="6" fill="currentColor" fillOpacity=".14" />
    <path d="m9.5 10 1.8 1.8 3.4-3.6" />
    <path d="m8.5 15 -1.5 5 5-2.4 5 2.4-1.5-5" />
  </svg>
);

export const IconScroll = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M7 4h11a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V6a2 2 0 0 0-2-2h3Z" fill="currentColor" fillOpacity=".12" />
    <path d="M6 4a2 2 0 0 0-2 2v2h4" />
    <path d="M10 9h6M10 12.5h6M10 16h4" />
  </svg>
);

export const IconSprout = ({ size = 22, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M12 20v-7" />
    <path d="M12 13c0-3.5-2.6-6-6.5-6C5.5 10.5 8 13 12 13Z" fill="currentColor" fillOpacity=".16" />
    <path d="M12 11c0-3 2.2-5 5.5-5 0 3-2.2 5-5.5 5Z" fill="currentColor" fillOpacity=".16" />
    <path d="M7 20h10" opacity=".5" />
  </svg>
);

export const IconFlask = ({ size = 22, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M9.5 3.5h5M10.5 3.5v5L5.4 17a2.4 2.4 0 0 0 2.1 3.5h9a2.4 2.4 0 0 0 2.1-3.5L13.5 8.5v-5" fill="currentColor" fillOpacity=".12" />
    <path d="M7.5 14.5h9" />
    <circle cx="11" cy="17.3" r=".9" fill="currentColor" stroke="none" />
    <circle cx="14" cy="18" r=".6" fill="currentColor" stroke="none" />
  </svg>
);

export const IconLock = ({ size = 22, className }: P) => (
  <svg {...base(size, className)}>
    <rect x="5" y="10.5" width="14" height="9.5" rx="2.5" fill="currentColor" fillOpacity=".14" />
    <path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" />
    <circle cx="12" cy="15.2" r="1.3" fill="currentColor" stroke="none" />
  </svg>
);

export const IconCheck = ({ size = 22, className }: P) => (
  <svg {...base(size, className)}>
    <circle cx="12" cy="12" r="8.5" fill="currentColor" fillOpacity=".14" />
    <path d="m8.5 12.2 2.4 2.4 4.6-5" />
  </svg>
);

export const IconWarn = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M12 4 21 19H3L12 4Z" fill="currentColor" fillOpacity=".14" />
    <path d="M12 10v4" />
    <circle cx="12" cy="16.6" r=".9" fill="currentColor" stroke="none" />
  </svg>
);

export const IconHeart = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path
      d="M12 20s-7.4-4.6-9-9.2C1.8 7.4 4 4.6 7.4 4.6c2 0 3.5 1.1 4.6 2.7 1.1-1.6 2.6-2.7 4.6-2.7 3.4 0 5.6 2.8 4.4 6.2-1.6 4.6-9 9.2-9 9.2Z"
      fill="currentColor"
      fillOpacity=".15"
    />
  </svg>
);

export const IconCompass = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <circle cx="12" cy="12" r="8.5" fill="currentColor" fillOpacity=".12" />
    <path d="m15.5 8.5-2 5-5 2 2-5 5-2Z" fill="currentColor" fillOpacity=".2" />
  </svg>
);

export const IconSpark = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M12 3.5 13.8 9l5.7 1.8-5.7 1.8L12 18.5l-1.8-5.9L4.5 10.8 10.2 9 12 3.5Z" fill="currentColor" fillOpacity=".16" />
    <path d="M18.5 16.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2Z" opacity=".65" />
  </svg>
);

export const IconMic = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <rect x="9" y="3.5" width="6" height="11" rx="3" fill="currentColor" fillOpacity=".18" />
    <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0" />
    <path d="M12 18v2.5M8.5 20.5h7" />
  </svg>
);

export const IconClose = ({ size = 18, className }: P) => (
  <svg {...base(size, className)}>
    <path d="m6.5 6.5 11 11M17.5 6.5l-11 11" />
  </svg>
);

export const IconPaperclip = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M19.5 11.6 12 19.1a4.5 4.5 0 0 1-6.4-6.4l7.8-7.8a3 3 0 0 1 4.2 4.2l-7.8 7.8a1.5 1.5 0 0 1-2.1-2.1l7.1-7.1" />
  </svg>
);

export const IconSpeaker = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M4 9.6h3l4.4-3.4v11.6L7 14.4H4a1 1 0 0 1-1-1v-2.8a1 1 0 0 1 1-1Z" fill="currentColor" fillOpacity=".16" />
    <path d="M15.2 9.4a3.6 3.6 0 0 1 0 5.2" />
    <path d="M17.8 6.8a7.2 7.2 0 0 1 0 10.4" />
  </svg>
);

export const IconSpeakerOff = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M4 9.6h3l4.4-3.4v11.6L7 14.4H4a1 1 0 0 1-1-1v-2.8a1 1 0 0 1 1-1Z" fill="currentColor" fillOpacity=".14" />
    <path d="m16 9.8 4.4 4.4M20.4 9.8 16 14.2" />
  </svg>
);

export const IconEye = ({ size = 18, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z" fill="currentColor" fillOpacity=".1" />
    <circle cx="12" cy="12" r="2.8" fill="currentColor" fillOpacity=".2" />
  </svg>
);

export const IconEyeOff = ({ size = 18, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M3 3l18 18" />
    <path d="M10.6 10.6a2.5 2.5 0 0 0 3.5 3.5" />
    <path d="M6.4 6.7C4 8.4 2.5 12 2.5 12s3.5 6 9.5 6c1.9 0 3.6-.5 5-1.3M9.8 6.2c.7-.1 1.4-.2 2.2-.2 6 0 9.5 6 9.5 6a14 14 0 0 1-2.5 3.2" />
  </svg>
);

export const IconSearch = ({ size = 18, className }: P) => (
  <svg {...base(size, className)}>
    <circle cx="11" cy="11" r="6.5" fill="currentColor" fillOpacity=".1" />
    <path d="m16 16 4.2 4.2" />
  </svg>
);

export const IconWave = ({ size = 18, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M4 10v4M8 7v10M12 4.5v15M16 7.5v9M20 10.5v3" />
  </svg>
);

export const IconPlus = ({ size = 18, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M12 5v14M5 12h14" />
  </svg>
);

export const IconTrash = ({ size = 17, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M4 7h16M9 7V5a1.5 1.5 0 0 1 1.5-1.5h3A1.5 1.5 0 0 1 15 5v2" />
    <path d="M6.5 7l.9 12a2 2 0 0 0 2 1.8h5.2a2 2 0 0 0 2-1.8l.9-12" fill="currentColor" fillOpacity=".1" />
  </svg>
);

export const IconEdit = ({ size = 17, className }: P) => (
  <svg {...base(size, className)}>
    <path d="M11 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-5" />
    <path d="m16.5 3.5 4 4L12 16l-4.5 1 1-4.5 8-9Z" fill="currentColor" fillOpacity=".14" />
  </svg>
);

export const IconChevronDown = ({ size = 16, className }: P) => (
  <svg {...base(size, className)}>
    <path d="m6.5 9.5 5.5 5.5 5.5-5.5" />
  </svg>
);

export const IconPhone = ({ size = 19, className }: P) => (
  <svg {...base(size, className)}>
    <path
      d="M6.6 3.8h2.6c.6 0 1.1.4 1.2 1l.6 2.8c.1.5-.1 1-.5 1.3l-1.5 1.1a11.5 11.5 0 0 0 5 5l1.1-1.5c.3-.4.8-.6 1.3-.5l2.8.6c.6.1 1 .6 1 1.2v2.6c0 .8-.7 1.4-1.5 1.4C10.5 19.8 4.2 13.5 5.2 5.3c.1-.8.7-1.5 1.4-1.5Z"
      fill="currentColor"
      fillOpacity=".15"
    />
  </svg>
);

export const IconPhoneOff = ({ size = 20, className }: P) => (
  <svg {...base(size, className)}>
    <path
      d="M3.8 14.2c4.8-3.8 11.6-3.8 16.4 0 .6.5.7 1.3.2 1.9l-1.6 1.8c-.4.5-1.1.6-1.7.3l-2.3-1.2a1.3 1.3 0 0 1-.7-1.2v-1.2a9.8 9.8 0 0 0-4.2 0v1.2c0 .5-.3 1-.7 1.2l-2.3 1.2c-.6.3-1.3.2-1.7-.3l-1.6-1.8c-.5-.6-.4-1.4.2-1.9Z"
      fill="currentColor"
      fillOpacity=".18"
    />
  </svg>
);
