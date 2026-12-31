import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { duration } from "./capacity";
import { amount, place } from "./experiment";
import { capacity, fakeServer } from "./test/server";
import type { Simulation } from "./types";

function start(hash: string) {
  window.location.hash = hash;
  return { user: userEvent.setup(), view: render(<App />) };
}

const ready = () => screen.findByRole("heading", { name: "Same requests, two orders" });

/** Only the exercise opens by itself. */
async function run(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "Run" }));
}

function checkTable(data: Simulation) {
  const rows = within(screen.getByRole("table", { name: /All results/ })).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(data.metrics.length);
  data.metrics.forEach((metric, index) => {
    const cells = within(rows[index]!).getAllByRole("cell");
    data.orders.forEach((order, n) => {
      expect(cells[n]!.textContent!.trim()).toBe(
        `${amount(metric.values[order.id]!)} ${place(metric, order.id)}`.trim(),
      );
    });
  });
}

describe("analyst capacity", () => {
  it("draws the two paper schedules and says who is left", async () => {
    fakeServer();
    start("#/capacity");
    await ready();
    const lane = (name: string) =>
      within(screen.getByRole("list", { name })).getAllByRole("listitem").map((e) => e.textContent);
    expect(lane("First come, first served, analyst 1")).toEqual(["ROUTINE-10–10", "ROUTINE-210–30"]);
    expect(lane("Urgent first, analyst 1")).toEqual([
      "URGENT-10–15", "ROUTINE-115–25", "ROUTINE-225–30, not finished",
    ]);
    expect(screen.getByText("Still waiting: URGENT-1 (urgent)")).toBeTruthy();
    expect(screen.getByText("Nobody is still waiting.")).toBeTruthy();
    checkTable(capacity.exercise);
    expect(document.body.textContent).not.toMatch(/\bresolved case/);
  });

  it("shows the approach whose requests are really used", async () => {
    fakeServer();
    const { user } = start("#/capacity?data=sample");
    await run(user);
    await ready();
    const select = await screen.findByRole<HTMLSelectElement>("combobox", { name: "Requests from" });
    expect(select.value).toBe(capacity.sample.approach.id);
    checkTable(capacity.sample);
  });

  it("puts every input into the address and the request", async () => {
    const server = fakeServer();
    const { user } = start("#/capacity?data=sample");
    await run(user);
    await ready();
    const analysts = await screen.findByRole("spinbutton", { name: /^Analysts/ });
    await user.clear(analysts);
    await user.type(analysts, "2");
    const days = screen.getByRole("spinbutton", { name: /Days before/ });
    await user.clear(days);
    await user.type(days, "7");
    await user.click(screen.getByRole("button", { name: "Run" }));
    await waitFor(() => expect(window.location.hash).toContain("analysts=2"));
    await waitFor(() =>
      expect(server.calls.some((c) => c.params.get("analysts") === "2" && c.params.get("waiting_limit") === "10080")).toBe(true),
    );
  });

  it("follows one case under both orders", async () => {
    fakeServer();
    const { user } = start("#/capacity");
    await ready();
    await user.click(screen.getByRole("link", { name: "ROUTINE-2" }));
    const heading = await screen.findByRole("heading", { name: "ROUTINE-2: from request to review" });
    await waitFor(() => expect(document.activeElement).toBe(heading));
    const section = heading.closest("section")!;
    expect(within(section).getByRole("region", { name: "First come, first served" }).textContent).toContain("Finished");
    const urgent = within(section).getByRole("region", { name: "Urgent first" }).textContent;
    expect(urgent).toContain("Later cases taken first: 1");
    expect(urgent).toContain("Not finished before the end");
  });

  it("shows one changed input at a time with the chosen value marked", async () => {
    fakeServer();
    const { user } = start("#/capacity?data=sample");
    await run(user);
    await ready();
    for (const sweep of capacity.sample.sweeps) expect(sweep.rows.filter((r) => r.chosen)).toHaveLength(1);
    const table = screen.getByRole("table", { name: "Analysts" });
    expect(table.querySelector("[aria-current]")!.textContent).toContain("1 (chosen)");
    expect(within(table).getAllByRole("row")[2]!.textContent).toContain("0 %");
  });

  it("downloads exactly the shown inputs", async () => {
    const server = fakeServer();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
    const { user } = start("#/capacity?data=sample&analysts=2");
    await run(user);
    await ready();
    await user.click(screen.getByRole("button", { name: /Download simulation/ }));
    expect(await screen.findByText("Downloaded.")).toBeTruthy();
    expect(server.calls.find((c) => c.params.has("format"))!.params.get("analysts")).toBe("2");
  });

  it("explains a rejected input", async () => {
    fakeServer();
    const { user } = start("#/capacity?data=nope");
    await run(user);
    expect((await screen.findByRole("alert")).textContent).toContain("unknown data");
  });

  it("has no automated accessibility violations", async () => {
    fakeServer();
    const { view } = start("#/capacity?item=ROUTINE-2");
    await screen.findByRole("heading", { name: /from request to review/ });
    const result = await axe.run(view.container, { rules: { "color-contrast": { enabled: false } } });
    expect(result.violations.map((v) => v.id)).toEqual([]);
  });

  it("writes durations without empty parts", () => {
    expect([null, 0, 5, 60, 1445, 2880].map(duration)).toEqual([
      "not finished", "0 min", "5 min", "1 h", "1 d 5 min", "2 d",
    ]);
  });
});
