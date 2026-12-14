import type { NextConfig } from "next";

// NOTE: rewrites are resolved at BUILD time, so API_INTERNAL_URL must be set when running `next build`.
// The browser talks only to this Next.js origin. /api/* is proxied to FastAPI so auth cookies are
// first-party (HttpOnly, SameSite=Lax) and no CORS is needed in the browser.
const API_INTERNAL_URL = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";

const isDev = process.env.NODE_ENV !== "production";
// Same-origin only: the browser talks to this origin (API proxied below), fonts are bundled, audio/blob URLs are
// local. Next.js injects inline bootstrap scripts, hence 'unsafe-inline' for scripts (no nonce pipeline yet);
// 'unsafe-eval' is needed by React only in development.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "media-src 'self' blob:",
  `connect-src 'self'${isDev ? " ws: wss:" : ""}`,
  "worker-src 'self' blob:",
  "manifest-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "microphone=(self), camera=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  // Cache Components is disabled on purpose: almost every page is per-user and the root layout reads the
  // locale cookie to set <html dir>. See docs/ARCHITECTURE.md (ADR-12).
  cacheComponents: false,
  // GitHub Codespaces serves the dev server at https://<name>-3000.app.github.dev (see .devcontainer).
  allowedDevOrigins: ["*.app.github.dev"],
  // Standalone output is used by the Docker image only (NEXT_OUTPUT=standalone).
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  poweredByHeader: false,
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_INTERNAL_URL}/api/:path*` }];
  },
  async headers() {
    return [
      { source: "/:path*", headers: securityHeaders },
      // the service worker must always be revalidated so updates reach installed apps
      { source: "/sw.js", headers: [{ key: "Cache-Control", value: "no-cache" }, { key: "Service-Worker-Allowed", value: "/" }] },
    ];
  },
};

export default nextConfig;
