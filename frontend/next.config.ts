import type { NextConfig } from "next";

const backendOrigin = process.env.FILMAGENT_API_ORIGIN || "http://127.0.0.1:8001";

// Next.js limits proxied request bodies to 10MB by default. Video uploads use
// the same API proxy as the rest of the app, so keep this aligned with the
// backend's 10GB MAX_UPLOAD_BYTES default.
const nextConfig: NextConfig = {
  output: "standalone",
  experimental: {
    middlewareClientMaxBodySize: "10gb",
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendOrigin}/api/:path*` }];
  },
};

export default nextConfig;
