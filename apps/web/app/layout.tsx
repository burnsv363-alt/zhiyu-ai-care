import type { Metadata, Viewport } from "next";
import SwRegister from "../components/SwRegister";
import Antd19Compat from "../components/shell/Antd19Compat";
import "./globals.css";

export const metadata: Metadata = {
  title: "智语 · 护理员沟通辅助",
  description: "养老机构私有化部署的护理员沟通辅助智能体",
  icons: {
    icon: "/icons/icon-192.png",
    apple: "/icons/apple-touch-icon.png",
  },
  appleWebApp: {
    capable: true,
    title: "智语",
    statusBarStyle: "default",
  },
};

export const viewport: Viewport = {
  themeColor: "#1558c0",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <Antd19Compat />
        {children}
        <SwRegister />
      </body>
    </html>
  );
}