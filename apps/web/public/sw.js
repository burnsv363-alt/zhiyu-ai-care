/* 智语 PWA service worker：只满足「可安装」，不缓存也不拦截任何请求。
   红线下业务数据必须实时（/api/* 与页面导航一律直连网络，绝不返回缓存里的旧记录）；
   导航若被拦截，服务端重定向（登录闸、手机/桌面分流）会被 fetch 跟随吞掉，URL 不跳转——所以不拦。
   离线由页面自身的错误态兜底。 */

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", () => {
  /* 空处理器：让浏览器识别为可安装 PWA；不做任何代理或缓存。 */
});