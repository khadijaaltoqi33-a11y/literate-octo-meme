import { NextResponse, type NextRequest } from "next/server";

// Optimistic check only (per Next.js guidance): no session cookie -> send to /login.
// Real authentication and authorization are enforced by the FastAPI backend on every request.
const PROTECTED = ["/app", "/onboarding", "/financier", "/economy", "/admin"];

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (PROTECTED.some((p) => pathname === p || pathname.startsWith(p + "/"))) {
    if (!request.cookies.has("dafter_rt")) {
      const url = request.nextUrl.clone();
      url.pathname = "/login";
      url.search = `?next=${encodeURIComponent(pathname + search)}`;
      return NextResponse.redirect(url);
    }
  }
  return NextResponse.next();
}

export const config = { matcher: ["/app/:path*", "/onboarding/:path*", "/financier/:path*", "/economy/:path*", "/admin/:path*", "/app", "/onboarding", "/financier", "/economy", "/admin"] };
