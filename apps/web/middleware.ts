import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// 只查 Cookie 存在性；真实校验在每个页面的 /api/auth/me 调用里（服务端会话说了算）。
// 网页端只有管理台；护理员工作台/练习只在手机端（/m/*），旧路径一律转到移动版。
export function middleware(request: NextRequest) {
  if (!request.cookies.has("zhiyu_session")) {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  const { pathname } = request.nextUrl;
  if (pathname === "/staff") return NextResponse.redirect(new URL("/m/staff", request.url));
  if (pathname === "/sandbox") return NextResponse.redirect(new URL("/m/sandbox", request.url));
  return NextResponse.next();
}

export const config = { matcher: ["/staff/:path*", "/admin/:path*", "/sandbox/:path*", "/m/:path*"] };
