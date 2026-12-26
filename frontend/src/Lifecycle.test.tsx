import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import { App } from "./App";
import { evidence, fakeServer } from "./test/server";

const TRANSFER = "TRN-03";
const LATE = "2026-12-14T11:00:00+05:00";

function start(hash: string) {
  window.location.hash = hash;
  return { user: userEvent.setup(), view: render(<App />) };
}

const caseReady = () => screen.findByRole("heading", { name: "Evidence in time order" });
const panel = (name: string) => screen.getByRole("region", { name });

describe("lifecycle cases", () => {
  it("lists people and administrator grants in one queue, filtered by type", async () => {
    fakeServer();
    const { user } = start("#/");
    const table = await screen.findByRole("table");
    const row = within(table).getByRole("row", { name: /TRN-03/ });
    expect(row.textContent).toContain("Transfer");
    expect(row.textContent).toContain("Rustam E.");
    expect(row.textContent).toContain("Finance clerk → Sales representative");
    await user.selectOptions(screen.getByLabelText("Case type"), "departure");
    expect(screen.getByText("1 of 7 cases")).toBeTruthy();
    expect(screen.getByRole("link", { name: "DEP-05" })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/ESCALATE|VERIFY|WATCH|CLOSE/);
  });

  it("separates expected access from observed access and shows no answer until asked", async () => {
    fakeServer();
    const { user } = start(`#/cases/${TRANSFER}`);
    await caseReady();
    const roles = within(panel("HR change")).getByRole("table", { name: /expected, not observed/ });
    const payroll = within(roles).getByRole("row", { name: /Payroll share/ });
    expect(within(payroll).getAllByRole("cell").map((c) => c.textContent)).toEqual(["yes", "no"]);
    const observed = document.getElementById("record-AL-1")!;
    expect(observed.textContent).toContain("Observed access");
    expect(observed.textContent).toContain("modify on Payroll share");
    expect(document.body.textContent).not.toMatch(/ACCESS_REMAINS|Controlling record|Checks \(/);

    await user.click(screen.getByRole("button", { name: "Show program recommendation" }));
    expect(await screen.findByText("ACCESS_REMAINS_AFTER_DEADLINE")).toBeTruthy();
    const program = panel("Program recommendation");
    expect(within(program).getByRole("heading", { name: "Checks (2)" })).toBeTruthy();
    expect(program.textContent).toContain("no longer lists it");
    expect(program.textContent).toContain("still lists it");
    expect(program.textContent).toContain("Owner of the previous department's resource");
    await user.click(within(program).getAllByRole("button", { name: "Show record AL-1" })[0]!);
    expect(document.activeElement).toBe(observed);
  });

  it("warns about a different person with the same name", async () => {
    fakeServer();
    start("#/cases/DEP-05");
    await caseReady();
    expect(panel("Sources and gaps").textContent).toContain(
      "belongs to P-1055, a different person with the same name",
    );
    expect(document.getElementById("record-LNK-2155")!.textContent).toContain("Different person");
    expect(panel("Accounts linked to this person").textContent).not.toContain("LNK-2155");
  });

  it("replays from the first record to the last and hides later arrivals", async () => {
    fakeServer();
    const first = Object.keys(evidence)
      .filter((key) => key.startsWith(`${TRANSFER}@`))
      .sort()[0]!;
    const cutoff = first.split("@")[1]!;
    const { user } = start(`#/cases/${TRANSFER}?as_of=${encodeURIComponent(cutoff)}`);
    await caseReady();
    expect(document.getElementById("record-AL-1")).toBeNull();
    expect(document.body.textContent).not.toContain("AL-1");
    expect(screen.getByText("No access list has arrived by this time.")).toBeTruthy();
    for (let steps = 0; steps < 20 && !document.getElementById("record-AL-1"); steps++) {
      const before = window.location.hash;
      await user.click(screen.getByRole("button", { name: /Next change/ }));
      await waitFor(() => expect(window.location.hash).not.toBe(before));
      await caseReady();
    }
    expect(document.getElementById("record-AL-1")).toBeTruthy();
  });

  it("has no automated accessibility violations", async () => {
    fakeServer();
    const { user, view } = start(`#/cases/${TRANSFER}?as_of=${encodeURIComponent(LATE)}`);
    await caseReady();
    await user.click(screen.getByRole("button", { name: "Show program recommendation" }));
    await screen.findByText("ACCESS_REMAINS_AFTER_DEADLINE");
    const result = await axe.run(view.container, { rules: { "color-contrast": { enabled: false } } });
    expect(result.violations.map((v) => v.id)).toEqual([]);
  });
});
