import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import { App } from "./App";
import { recordId } from "./components/EvidenceList";
import { evidence, fakeServer } from "./test/server";

function start(id: string) {
  window.location.hash = `#/cases/${id}`;
  return { user: userEvent.setup(), view: render(<App />) };
}

const record = async (ref: string) => {
  await screen.findByRole("heading", { name: "Evidence in time order" });
  return document.getElementById(recordId(ref))!;
};

describe("imported lab captures", () => {
  it("shows each source field exactly as it stands in the file", async () => {
    fakeServer();
    const { user } = start("LAB-02");
    const item = await record("SEC-1010:5121");
    await user.click(within(item).getByText(/Source file of SEC-1010:5121/));
    const origin = evidence["LAB-02@2026-12-14T10:45:00+05:00"]!.records.find((r) => r.ref === "SEC-1010:5121")!.origin!;
    expect(item.textContent).toContain("security-1010.xml, entry 2");
    expect(item.textContent).toContain(origin.sha256);
    const rows = within(within(item).getByRole("table", { name: /as they stand/ })).getAllByRole("row");
    expect(rows.slice(1).map((r) => r.textContent)).toEqual(
      origin.fields.map(([name, path, value]) => `${name}${path}${value ?? "not in the file"}`),
    );
  });

  it("keeps a failed member list apart from an empty one", async () => {
    fakeServer();
    start("LAB-02");
    const item = await record("MEM-1035");
    expect(item.textContent).toContain("Membership snapshot · failed");
    expect(item.textContent).toContain("a missing name proves nothing");
    expect(within(item).queryByText(/Source file/)).toBeNull();
    expect(screen.getByText("Snapshot MEM-1035: collection failed.")).toBeTruthy();
  });

  it("names a filtered export before any recommendation", async () => {
    fakeServer();
    start("LAB-03");
    const item = await record("SEC-1040");
    expect(item.textContent).toContain("only events by lab.helpdesk");
    expect(screen.getByText(/Event export SEC-1040 was filtered/)).toBeTruthy();
    expect(screen.getByText("Event export · filtered")).toBeTruthy();
    expect(screen.queryByText("Event export · complete")).toBeNull();
    expect(screen.queryByText("EVENT_SOURCE_INCOMPLETE")).toBeNull();
  });

  it("says nothing about source files for a case typed by hand", async () => {
    fakeServer();
    start("CASE-01");
    await record("E401");
    expect(screen.queryByText(/Source file/)).toBeNull();
  });

  it("has no automated accessibility violations with the fields open", async () => {
    fakeServer();
    const { user, view } = start("LAB-02");
    const item = await record("SEC-1010:5121");
    await user.click(within(item).getByText(/Source file/));
    const result = await axe.run(view.container, { rules: { "color-contrast": { enabled: false } } });
    expect(result.violations.map((v) => v.id)).toEqual([]);
  });
});
