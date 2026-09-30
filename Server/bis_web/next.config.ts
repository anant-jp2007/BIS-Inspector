import type { NextConfig } from "next";

// The browser talks to the FastAPI backend through this same-origin proxy (/api/*),
// so there are no CORS preflights and it works behind any single host.
const BACKEND = process.env.BIS_API_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND}/:path*` }];
  },
  devIndicators: false,
  experimental: {
    proxyTimeout: 180_000, // LLM-backed endpoints can take up to a minute
  },
};

export default nextConfig;

