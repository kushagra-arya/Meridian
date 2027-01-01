// @vitest-environment jsdom
import { render, screen, cleanup, act } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { it, expect, vi, beforeEach, afterEach } from "vitest"
import { ThemeSwitch } from "../src/lib/theme"
import { themeKey } from "../src/lib/theme-init"

let media: EventTarget & { matches: boolean }
beforeEach(() => {
  media = Object.assign(new EventTarget(), { matches: false })
  vi.stubGlobal("matchMedia", () => media)
  document.documentElement.dataset.theme = "light"
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  localStorage.removeItem(themeKey)
  delete document.documentElement.dataset.theme
})
it("lets a keyboard user switch modes and keeps the explicit choice above system changes", async () => {
  const user = userEvent.setup()
  render(<ThemeSwitch />)
  const dark = screen.getByRole("button", { name: "Dark mode" })
  await user.tab()
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Light mode", pressed: true }))
  await user.tab()
  await user.keyboard("{Enter}")
  expect(localStorage.getItem(themeKey)).toBe("dark")
  expect(document.documentElement.dataset.theme).toBe("dark")
  act(() => {
    media.dispatchEvent(new Event("change"))
  })
  expect(dark.getAttribute("aria-pressed")).toBe("true")
})
it("follows the system preference until a user selects a mode and follows saved changes in other tabs", () => {
  render(<ThemeSwitch />)
  media.matches = true
  act(() => {
    media.dispatchEvent(new Event("change"))
  })
  expect(document.documentElement.dataset.theme).toBe("dark")
  localStorage.setItem(themeKey, "light")
  act(() => {
    window.dispatchEvent(new StorageEvent("storage", { key: themeKey, newValue: "light" }))
  })
  expect(document.documentElement.dataset.theme).toBe("light")
})
it("can change colors even when writing preferences is blocked", async () => {
  const user = userEvent.setup()
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("no storage")
  })
  render(<ThemeSwitch />)
  await user.click(screen.getByRole("button", { name: "Dark mode" }))
  expect(document.documentElement.dataset.theme).toBe("dark")
})
