import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { amount, place } from "./experiment";
import { experiments, failure, fakeServer } from "./test/server";
import type { Measure } from "./types";

const { comparison } = experiments;

function start(hash: string) {
  window.location.hash = hash;
  return { user: userEvent.setup(), view: render(<App />) };
}

const results = () => screen.findByRole("heading", { name: "Results" });

describe("policy experiments", () => {
  it("keeps the true answers hidden until they are asked for", async () => {
    const server = fakeServer();
    const { user } = start("#/experiments");
    const compare = await screen.findByRole("link", { name: "Compare with what truly happened" });
    expect(server.calls.some((c) => c.path.includes("comparison"))).toBe(false);
    expect(document.body.textContent).not.toContain("truly had access");
    expect(document.body.textContent).toContain(comparison.dataset.fingerprint);
    compare.focus();
    await user.keyboard("{Enter}");
    const heading = await results();
    await waitFor(() => expect(document.activeElement).toBe(heading));
    expect(document.body.textContent).toContain("3 of 6 items truly had access");
  });

  it("shows every value with its unit and place, good or bad", async () => {
    fakeServer();
    start("#/experiments?data=sample&results=1");
    await results();
    const table = screen.getByRole("table", { name: /All results/ });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(comparison.metrics.length);
    comparison.metrics.forEach((metric, index) => {
      const cells = within(rows[index]!).getAllByRole("cell");
      expect(rows[index]!.textContent).toContain(`(${metric.unit})`);
      comparison.approaches.forEach((a, n) => {
        expect(cells[n]!.textContent!.trim()).toBe(
          `${amount(metric.values[a.id]!)} ${place(metric, a.id)}`.trim(),
        );
      });
    });
    const minutes = rows.find((r) => r.textContent!.startsWith("Estimated review time"))!;
    expect(within(minutes).getAllByRole("cell")[2]!.textContent).toBe("95 worst");
  });

  it("lets the keyboard reach a table that scrolls sideways", async () => {
    fakeServer();
    start("#/experiments?data=sample&results=1");
    await results();
    const region = screen.getByRole("region", { name: "Alerts by pair of approaches" });
    expect(region.tabIndex).toBe(0);
    expect(within(region).getByRole("table")).toBeTruthy();
  });

  it("gives the bars the same numbers as the table", async () => {
    fakeServer();
    start("#/experiments?data=sample&results=1");
    await results();
    for (const a of comparison.approaches) {
      const value = (id: string) => comparison.metrics.find((m) => m.id === id)!.values[a.id];
      expect(
        screen.getByRole("img", {
          name: `${a.name}: ${value("found")} alert raised, ${value("asked_only")} only a check requested, ${value("missed")} nothing raised`,
        }),
      ).toBeTruthy();
    }
  });

  it("leads from a difference to every step of that item", async () => {
    fakeServer();
    const { user } = start("#/experiments?data=sample&results=1");
    await results();
    await user.click(screen.getByRole("link", { name: "ITEM-5" }));
    const heading = await screen.findByRole("heading", { name: "ITEM-5: every step" });
    await waitFor(() => expect(document.activeElement).toBe(heading));
    const section = heading.closest("section")!;
    expect(section.textContent).toContain("No record that could prove it ever arrived.");
    const steps = experiments.items["ITEM-5"]!.approaches.flatMap((a) => a.steps);
    expect(within(section).getAllByRole("listitem")).toHaveLength(steps.length);
    expect(window.location.hash).toContain("item=ITEM-5");
  });

  it("never shows an experiment item in the case queue", async () => {
    fakeServer();
    const { user } = start("#/experiments?data=sample&results=1");
    await results();
    await user.click(screen.getByRole("link", { name: "Queue" }));
    await screen.findByRole("link", { name: "CASE-02" });
    expect(document.body.textContent).not.toContain("ITEM-");
  });

  it("downloads the comparison and reports a failure", async () => {
    const server = fakeServer();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
    const { user } = start("#/experiments?data=sample&results=1");
    await results();
    server.override((c) => (c.params.has("format") ? failure(500, "x", "It broke.") : undefined));
    await user.click(screen.getByRole("button", { name: /Download comparison/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("It broke.");
    server.restore();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Downloaded.")).toBeTruthy();
  });

  it("explains an unknown dataset", async () => {
    fakeServer();
    const { user } = start("#/experiments?data=nope&results=1");
    await user.click(await screen.findByRole("button", { name: "Open dataset" }));
    expect((await screen.findByRole("alert")).textContent).toContain("sample");
    expect(screen.queryByRole("heading", { name: "Results" })).toBeNull();
  });

  it("has no automated accessibility violations", async () => {
    fakeServer();
    const { view } = start("#/experiments?data=sample&results=1&item=ITEM-6");
    await screen.findByRole("heading", { name: "ITEM-6: every step" });
    const result = await axe.run(view.container, { rules: { "color-contrast": { enabled: false } } });
    expect(result.violations.map((v) => v.id)).toEqual([]);
  });
});

describe("wording of results", () => {
  const measure = (values: Record<string, number | null>, rest: Partial<Measure>): Measure => ({
    id: "x", label: "", unit: "", better: "lower", definition: "", best: [], worst: [], tie: false,
    values, ...rest,
  });

  it("names ties and missing values", () => {
    expect(place(measure({ a: 1, b: 1 }, { tie: true }), "a")).toBe("tie");
    expect(place(measure({ a: null, b: 1 }, { best: ["b"] }), "a")).toBe("");
    expect(place(measure({ a: 1, b: 1, c: 2 }, { best: ["a", "b"], worst: ["c"] }), "b")).toBe("shared best");
    expect([amount(null), amount(0), amount(1613), amount(1234567.25)]).toEqual([
      "none", "0", "1,613", "1,234,567.25",
    ]);
  });
});
