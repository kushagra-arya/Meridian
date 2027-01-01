import type { Metadata } from "next"
import { initTheme } from "@/lib/theme-init"
import "@fontsource-variable/geist"
import "@fontsource/ibm-plex-mono/400.css"
import "@fontsource/ibm-plex-mono/500.css"
import "./globals.css"
export const metadata: Metadata = {
  title: "MERIDIAN · Quantitative Economic Intelligence",
  description: "Macroeconomic research workspace",
}
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: initTheme }} />
      </head>
      <body>{children}</body>
    </html>
  )
}
