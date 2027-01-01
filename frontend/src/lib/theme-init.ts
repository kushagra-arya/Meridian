export const themeKey = "meridian-theme"
export const mediaQuery = "(prefers-color-scheme: dark)"
export type Theme = "light" | "dark"

// Only static constants enter this script. Set the root before the page is painted.
export const initTheme = `(() => {
  let saved;
  try { saved = localStorage.getItem("${themeKey}") } catch {}
  document.documentElement.dataset.theme = saved === "light" || saved === "dark"
    ? saved : window.matchMedia("${mediaQuery}").matches ? "dark" : "light";
})()`
