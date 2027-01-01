import type { NextConfig } from "next"
const config: NextConfig = {
  devIndicators: false,
  poweredByHeader: false,
  agentRules: false,
  experimental: { cpus: 3, agentUpgrade: false },
  distDir: process.env.MERIDIAN_WORKSPACE_BUILD === "1" ? ".next-workspace" : ".next",
}
export default config
