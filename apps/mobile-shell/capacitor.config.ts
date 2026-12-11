import type { CapacitorConfig } from "@capacitor/cli";

/**
 * 安卓壳配置。
 *
 * 壳本身不打包前端产物：走 server.url 直接加载正在跑的护理员端，
 * 这样改了网页不用重新装 APK（演示现场省事）。
 *
 * 默认直连阿里云公网 HTTPS 3001 端口，配合内置私有根 CA 实现免证书警告录麦。
 * 本地局域网联调时可通过环境变量 ZHIYU_APP_URL 临时覆盖。
 */
const url = process.env.ZHIYU_APP_URL || "https://60.205.252.219:3001/m/staff";
const isHttps = url.startsWith("https://");

const config: CapacitorConfig = {
  appId: "com.zhiyu.care",
  appName: "智语照护",
  webDir: "www",
  server: {
    url,
    cleartext: true,
    androidScheme: isHttps ? "https" : "http",
  },
  android: {
    allowMixedContent: true,
    // Android 15 强制沉浸式：让 WebView 自动避开状态栏与底部手势条，顶栏不再被系统图标遮挡
    adjustMarginsForEdgeToEdge: "force",
  },
};

export default config;
