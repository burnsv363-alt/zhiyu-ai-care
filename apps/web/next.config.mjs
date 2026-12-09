import os from "node:os";

const API_TARGET = process.env.API_PROXY_TARGET || "http://127.0.0.1:8000";

// 手机真机调试：Next 15 dev 会拦截来自非 localhost 的 /_next/* 跨源请求（表现为页面能开但按钮无反应）。
// 把本机所有 IPv4 加进白名单；IP 变化时重启 dev 即自动更新。
const lanOrigins = Object.values(os.networkInterfaces()).flat()
  .filter((i) => i && i.family === "IPv4" && !i.internal)
  .map((i) => i.address);

const extraDevOrigins = (process.env.EXTRA_DEV_ORIGINS || "")
  .split(",")
  .map((s) => s.trim())
  .filter(Boolean);

const TUNNEL_DEV_ORIGINS = [
  "*.trycloudflare.com",
  "*.cpolar.cn",
  "**.cpolar.cn",
  "*.cpolar.top",
  "**.cpolar.top",
  "*.cpolar.io",
  "**.cpolar.io",
  "*.natfrp.cloud",
  "**.natfrp.cloud",
  "*.frp.one",
  "*.oicp.net",
  "*.vicp.fun",
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  distDir: process.env.NEXT_DIST_DIR || ".next",
  reactStrictMode: true,
  eslint: { ignoreDuringBuilds: true },
  // 演示与截图时不显示左下角的 Next 开发指示器（黑圆点），它不属于产品界面。
  devIndicators: false,
  transpilePackages: ["@zhiyu/shared"],
  allowedDevOrigins: [...new Set([...lanOrigins, "127.0.0.1", "localhost", ...TUNNEL_DEV_ORIGINS, ...extraDevOrigins])],
  async rewrites() {
    // 前端用相对路径 /api/*，同源反代到本机 API：手机只访问 web 端口，无跨域、Cookie 直通。
    return [{ source: "/api/:path*", destination: `${API_TARGET}/api/:path*` }];
  },
};

export default nextConfig;