import type { CapacitorConfig } from "@capacitor/cli";

/**
 * 安卓壳配置。
 *
 * 壳本身不打包前端产物：走 server.url 直接加载正在跑的护理员端，
 * 这样改了网页不用重新装 APK（演示现场省事）。
 *
 * 地址优先取环境变量 ZHIYU_APP_URL，其次用局域网 IP + http（3000 端口）。
 * 用 http 就必须开 cleartext（见 android/app/src/main/AndroidManifest.xml）。
 */
const url = process.env.ZHIYU_APP_URL || "http://10.64.141.1:3000/m/staff";

const config: CapacitorConfig = {
  appId: "com.zhiyu.care",
  appName: "智语照护",
  webDir: "www",
  server: {
    url,
    cleartext: true,
    androidScheme: "http",
  },
  android: {
    allowMixedContent: true,
  },
};

export default config;
