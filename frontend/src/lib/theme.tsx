"use client"

import { Moon, Sun } from "lucide-react"
import { useEffect, useSyncExternalStore } from "react"
import { mediaQuery, themeKey, type Theme } from "./theme-init"

function subscribe(notify: () => void) {
  window.addEventListener("meridian-theme-change", notify)
  return () => window.removeEventListener("meridian-theme-change", notify)
}
function activeTheme(): Theme {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark"
}

export function useTheme() {
  return useSyncExternalStore(subscribe, activeTheme, () => "dark" as Theme)
}

function apply(theme: Theme) {
  document.documentElement.dataset.theme = theme
  window.dispatchEvent(new Event("meridian-theme-change"))
}

function choose(theme: Theme) {
  try {
    localStorage.setItem(themeKey, theme)
  } catch {
    /* Session-only mode */
  }
  apply(theme)
}

export function ThemeSwitch() {
  const mode = useTheme()
  useEffect(() => {
    const media = window.matchMedia(mediaQuery)
    const followPreference = () => {
      try {
        const saved = localStorage.getItem(themeKey)
        apply(saved === "light" || saved === "dark" ? saved : media.matches ? "dark" : "light")
      } catch {
        /* Explicit choices still work without storage. */
      }
    }
    function sync(e: StorageEvent) {
      if (e.key === themeKey || e.key === null) followPreference()
    }
    media.addEventListener("change", followPreference)
    window.addEventListener("storage", sync)
    return () => {
      media.removeEventListener("change", followPreference)
      window.removeEventListener("storage", sync)
    }
  }, [])
  return (
    <div className="theme-switch" role="group" aria-label="Color theme">
      {(["light", "dark"] as const).map((theme) => {
        const Icon = theme === "light" ? Sun : Moon
        const label = theme === "light" ? "Light" : "Dark"
        return (
          <button
            key={theme}
            type="button"
            aria-pressed={mode === theme}
            aria-label={label + " mode"}
            title={label + " mode"}
            data-mode={theme}
            onClick={() => choose(theme)}
          >
            <Icon aria-hidden="true" />
            <span>{label}</span>
          </button>
        )
      })}
    </div>
  )
}
