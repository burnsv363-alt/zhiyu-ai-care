"use client";

import { useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { unstableSetRender } from "antd-mobile";

/**
 * React 19 移除了 ReactDOM.render / unmountComponentAtNode，
 * 而 antd-mobile v5 的 Dialog/Toast 等命令式组件仍走旧渲染入口。
 * 用官方兼容钩子接管，否则 Dialog.confirm 会静默失败。
 */
export default function Antd19Compat() {
  useEffect(() => {
    const roots = new WeakMap<Element | DocumentFragment, Root>();
    unstableSetRender((node, container) => {
      let root = roots.get(container);
      if (!root) {
        root = createRoot(container);
        roots.set(container, root);
      }
      root.render(node);
      return async () => {
        await new Promise((r) => setTimeout(r, 0));
        root?.unmount();
        roots.delete(container);
      };
    });
  }, []);
  return null;
}