import type { NextConfig } from "next";

// L'API n'est jamais appelée directement par le navigateur : toutes les requêtes passent par
// /api/* (même origine), ce qui permet un cookie de session httpOnly + SameSite=strict.
// Render fournit l'adresse privée de l'API sous la forme « hôte:port » (sans schéma) : http:// est alors ajouté.
const RAW_API_URL = process.env.API_INTERNAL_URL || "http://localhost:8000";
const API_INTERNAL_URL = /^https?:\/\//.test(RAW_API_URL) ? RAW_API_URL : `http://${RAW_API_URL}`;

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(self)" },
];

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_INTERNAL_URL}/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default config;
