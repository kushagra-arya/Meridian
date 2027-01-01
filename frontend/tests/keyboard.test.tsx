// @vitest-environment jsdom
import { render, screen, cleanup } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { it, expect, vi, afterEach } from "vitest"
import { Seg, Select, Wait, Empty } from "../src/lib/ui"
afterEach(cleanup)
it("activates presets with Tab and Enter", async () => {
  const user = userEvent.setup(),
    change = vi.fn()
  render(<Seg options={["1Y", "3Y", "All"]} value="1Y" label="Chart history" onChange={change} />)
  await user.tab()
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "1Y", pressed: true }))
  await user.tab()
  await user.keyboard("{Enter}")
  expect(change).toHaveBeenCalledWith("3Y")
})
it("operates economy selection through its label", async () => {
  const user = userEvent.setup(),
    change = vi.fn()
  render(
    <Select label="Economy" value="USA" options={{ USA: "United States", IND: "India" }} onChange={change} />,
  )
  const select = screen.getByRole("combobox", { name: "Economy" })
  await user.tab()
  expect(document.activeElement).toBe(select)
  await user.selectOptions(select, "IND")
  expect(change).toHaveBeenCalledWith("IND")
})
it("offers an accessible retry instead of a zero reading", async () => {
  const user = userEvent.setup(),
    retry = vi.fn()
  render(<Wait q={{ loading: false, error: "Offline", retry }} />)
  expect(screen.getByRole("status").textContent).toContain("Offline")
  await user.tab()
  await user.keyboard(" ")
  expect(retry).toHaveBeenCalledOnce()
})
it("hides child results while loading", () => {
  render(
    <Wait q={{ loading: true, retry: vi.fn() }}>
      <Empty title="Prior period" />
    </Wait>,
  )
  expect(screen.queryByText("Prior period")).toBeNull()
  expect(screen.getByRole("status").getAttribute("aria-label")).toMatch(/Loading/)
})
