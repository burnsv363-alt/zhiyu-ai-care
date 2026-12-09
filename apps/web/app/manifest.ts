import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "智语 · 护理员沟通辅助",
    short_name: "智语",
    description: "养老机构内网部署的护理员沟通辅助工具：沟通有依据、记录可追溯、交班不掉事。",
    start_url: "/",
    display: "standalone",
    background_color: "#f4f8fd",
    theme_color: "#1558c0",
    lang: "zh-CN",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
  };
}