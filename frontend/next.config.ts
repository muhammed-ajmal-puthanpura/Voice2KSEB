import type { NextConfig } from "next";

/**
 * The dashboard talks to the FastAPI backend through a server-side rewrite so
 * the browser only ever calls same-origin /api/... paths. This keeps the
 * backend URL out of client code and avoids CORS/preview-host issues.
 */
const backend = process.env.BACKEND_INTERNAL_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  async rewrites() {
    return [
      {
        source: "/api/backend/:path*",
        destination: `${backend}/api/v1/:path*`,
      },
      {
        source: "/api/health",
        destination: `${backend}/health`,
      },
    ];
  },
};

export default nextConfig;
