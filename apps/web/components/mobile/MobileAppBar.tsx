"use client";

import { useRouter } from "next/navigation";

/** 移动端统一 AppBar：左返回或自定义入口 + 标题 + 右侧动作。 */
export default function MobileAppBar({ title, back = true, left, action }: {
  title: string;
  back?: boolean;
  left?: React.ReactNode;
  action?: React.ReactNode;
}) {
  const router = useRouter();
  return (
    <div className="m2-appbar">
      {left ? left : back ? (
        <button type="button" className="m2-ab-back" aria-label="返回" onClick={() => router.back()}>‹</button>
      ) : <span style={{ width: 40 }} />}
      <span className="m2-ab-title">{title}</span>
      {action ?? <span style={{ width: 40 }} />}
    </div>
  );
}