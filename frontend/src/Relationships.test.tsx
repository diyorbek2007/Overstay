import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { BOX, layout, MAX_DRAWN } from "./layout";
import { AT_0942, AT_0945, fakeServer, relationships } from "./test/server";
import type { GraphLink, GraphNode, Relationships } from "./types";

const CASE_02 = relationships[`CASE-02@${AT_0945}`]!;
const DEP_05 = Object.entries(relationships).find(([key]) => key.startsWith("DEP-05@"))![1];

function start(hash: string) {
  window.location.hash = hash;
  return { user: userEvent.setup(), view: render(<App />) };
}

const ready = () => screen.findByRole("heading", { name: "All relationships" });
const table = () => screen.getByRole("table");

describe("relationships view", () => {
  it("draws the same numbered links as the table", async () => {
    fakeServer();
    const { user } = start("#/cases/CASE-02/relationships");
    await ready();
    expect(within(table()).getAllByRole("row")).toHaveLength(CASE_02.links.length + 1);
    const badges = () => [...document.querySelectorAll(".badge text")].map((e) => e.textContent!.split(" ")[0]);
    const ids = (links: GraphLink[]) => links.map((k) => k.id.slice(1)).sort();
    expect(badges().sort()).toEqual(ids(CASE_02.links.filter((k) => k.basis !== "inferred")));
    await user.click(screen.getByRole("checkbox", { name: "Show inferred paths" }));
    expect(badges().sort()).toEqual(ids(CASE_02.links));
  });

  it("names the scale button by what it shows", async () => {
    fakeServer();
    start("#/cases/CASE-02/relationships");
    await ready();
    const button = screen.getByRole("button", { name: /change to actual size/ });
    expect(button.getAttribute("aria-label")).toContain(button.textContent);
  });

  it("lists every link with full identifiers, basis, age and record links", async () => {
    fakeServer();
    start("#/cases/CASE-02/relationships");
    await ready();
    const nodes = new Map(CASE_02.nodes.map((n) => [n.id, n]));
    const rows = within(table()).getAllByRole("row").slice(1);
    CASE_02.links.forEach((link, index) => {
      const text = rows[index]!.textContent!;
      for (const part of [nodes.get(link.source)!.label, nodes.get(link.target)!.label, link.meaning, link.basis, link.note])
        expect(text).toContain(part);
      expect(text).toContain(nodes.get(link.source)!.ref ?? nodes.get(link.source)!.identifier);
      for (const ref of link.refs)
        expect(within(rows[index]!).getByRole("link", { name: `Open record ${ref}` })).toBeTruthy();
    });
    expect(document.body.textContent).not.toMatch(/ESCALATE|VERIFY|WATCH|CLOSE|MEMBER_OBSERVED/);
  });

  it("walks by keyboard from the queue to one link, its record and back", async () => {
    fakeServer();
    const { user } = start("#/");
    (await screen.findByRole("link", { name: "CASE-02" })).focus();
    await user.keyboard("{Enter}");
    (await screen.findByRole("link", { name: "Relationships at this time" })).focus();
    await user.keyboard("{Enter}");
    await ready();
    screen.getByRole("button", { name: "Show relationship 4" }).focus();
    await user.keyboard("{Enter}");
    const details = await screen.findByRole("heading", { name: "Relationship 4" });
    await waitFor(() => expect(document.activeElement).toBe(details));
    expect(window.location.hash).toContain("link=L4");
    const region = screen.getByRole("region", { name: "Relationship 4" });
    expect(region.textContent).toContain("field.tech is listed in Membership snapshot");
    within(region).getByRole("link", { name: "Open record S28" }).focus();
    await user.keyboard("{Enter}");
    await screen.findByRole("heading", { name: "Evidence in time order" });
    await waitFor(() => expect(document.activeElement?.id).toBe("record-S28"));
    expect(new URLSearchParams(window.location.hash.split("?")[1]).get("as_of")).toBe(AT_0945);
  });

  it("follows the replay cutoff", async () => {
    fakeServer();
    start(`#/cases/CASE-02/relationships?as_of=${encodeURIComponent(AT_0942)}`);
    await ready();
    expect(document.body.textContent).not.toContain("S28");
    expect(screen.getByRole("link", { name: /Back to case/ }).getAttribute("href")).toContain(
      encodeURIComponent(AT_0942),
    );
  });

  it("names people who share a name and are not connected", async () => {
    fakeServer();
    start("#/cases/DEP-05/relationships");
    await ready();
    const apart = screen.getByRole("heading", { name: "Not connected to the subject of this case" })
      .nextElementSibling!;
    expect(apart.textContent).toContain("Kamola R. (P-1055)");
    expect(apart.textContent).not.toContain("P-1005");
  });

  it("downloads the relationships for the same cutoff", async () => {
    const server = fakeServer();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
    const { user } = start("#/cases/CASE-02/relationships");
    await ready();
    await user.click(screen.getByRole("button", { name: /Download relationships/ }));
    expect(await screen.findByText("Downloaded.")).toBeTruthy();
    const call = server.calls.find((c) => c.params.get("format") === "markdown")!;
    expect(call.params.get("as_of")).toBe(AT_0945);
  });

  it("has no automated accessibility violations", async () => {
    fakeServer();
    const { view } = start("#/cases/DEP-05/relationships?link=L1");
    await ready();
    const result = await axe.run(view.container, { rules: { "color-contrast": { enabled: false } } });
    expect(result.violations.map((v) => v.id)).toEqual([]);
  });
});

describe("diagram layout", () => {
  const overlap = (plan: ReturnType<typeof layout>) =>
    plan.nodes.some((a, i) =>
      plan.nodes.slice(i + 1).some(
        (b) =>
          Math.abs(a.x - b.x) < BOX.width && Math.abs(a.y - b.y) < BOX.height,
      ),
    );

  it("never overlaps boxes or numbers and stays inside its size", () => {
    for (const [key, data] of Object.entries(relationships)) {
      const plan = layout(data, true);
      expect(overlap(plan), key).toBe(false);
      plan.links.forEach((a, i) => {
        for (const b of plan.links.slice(i + 1))
          expect(
            Math.abs(a.label[0] - b.label[0]) >= 26 || Math.abs(a.label[1] - b.label[1]) >= 20,
            `${key}: ${a.link.id} and ${b.link.id}`,
          ).toBe(true);
      });
      for (const { x, y } of plan.nodes) {
        expect(x + BOX.width).toBeLessThanOrEqual(plan.width);
        expect(y + BOX.height).toBeLessThanOrEqual(plan.height);
      }
    }
  });

  it("keeps unconnected items below a divider", () => {
    const plan = layout(DEP_05, true);
    for (const { node, y } of plan.nodes)
      expect(y > plan.apart!).toBe(node.distance === null);
  });

  it("draws the nearest items of a dense case and counts the rest", () => {
    const node = (n: number): GraphNode => ({
      id: `account:${n}`, kind: "account", label: `a${n}`, identifier: `S-${n}`, ref: null,
      detail: "", focal: n === 0, distance: n === 0 ? 0 : 2,
    });
    const list: GraphNode = { ...node(0), id: "observation:S", kind: "observation", ref: "S", focal: false, distance: 1 };
    const accounts = Array.from({ length: 120 }, (_, n) => node(n));
    const links = accounts.map((a, n): GraphLink => ({
      ...CASE_02.links[3]!, id: `L${n + 1}`, source: a.id, target: list.id,
    }));
    const dense: Relationships = { ...CASE_02, nodes: [accounts[0]!, list, ...accounts.slice(1)], links };
    const plan = layout(dense, true);
    expect(plan.nodes).toHaveLength(MAX_DRAWN);
    expect(plan.nodes.some((p) => p.node.focal)).toBe(true);
    expect(plan.left).toEqual({ nodes: 121 - MAX_DRAWN, links: 120 - (MAX_DRAWN - 1) });
    expect(overlap(plan)).toBe(false);
  });
});
