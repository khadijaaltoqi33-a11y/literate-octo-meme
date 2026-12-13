import type { NextConfig } from "next";

// NOTE: rewrites are resolved at BUILD time, so API_INTERNAL_URL must be set when running `next build`.
// The browser talks only to this Next.js origin. /api/* is proxied to FastAPI so auth cookies are
// first-party (HttpOnly, SameSite=Lax) and no CORS is needed in the browser.
const API_INTERNAL_URL = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "microphone=(self), camera=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  // Cache Components is disabled on purpose: almost every page is per-user and the root layout reads the
  // locale cookie to set <html dir>. See docs/ARCHITECTURE.md (ADR-12).
  cacheComponents: false,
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
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
