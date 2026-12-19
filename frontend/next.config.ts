import type { NextConfig } from "next";

const config: NextConfig = {
  agentRules: false,
  output: "standalone",
  experimental: { proxyClientMaxBodySize: "260mb" },
  async rewrites() {
    const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
    return [
      { source: "/api/:path*", destination: `${backend}/api/:path*` },
      { source: "/sitemap.xml", destination: `${backend}/api/sitemap.xml` },
      { source: "/robots.txt", destination: `${backend}/api/robots.txt` },
    ];
  },
};
export default config;
