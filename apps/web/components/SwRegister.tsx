"use client";

import { useEffect } from "react";

/** 注册 PWA service worker（仅安全上下文；HTTPS/localhost 之外浏览器会直接跳过）。 */
export default function SwRegister() {
  useEffect(() => {
    if (typeof navigator === "undefined" || !("serviceWorker" in navigator) || !window.isSecureContext) return;
    navigator.serviceWorker.register("/sw.js").catch(() => {
      /* 注册失败不影响主流程 */
    });
  }, []);
  return null;
}