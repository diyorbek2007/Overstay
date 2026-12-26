import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { expect, it, vi } from "vitest";
import { App } from "./App";
import { moments } from "./components/Chronology";
import { toCutoff } from "./components/ReplayBar";
import { compareTime } from "./format";
import { AT_0942, AT_0945, evidence, fakeServer, queue, reply } from "./test/server";

function open(hash: string) {
  window.location.hash = hash;
  render(<App />);
  return userEvent.setup();
}

it("filters the overview, sorts and resets without asking for an evaluation", async () => {
  const server = fakeServer();
  const user = open("#/");
  await user.click(await screen.findByRole("button", {name: /Awaiting review/}));
  expect(location.hash).toContain("review=not_reviewed");
  await user.click(screen.getByRole("button", {name: "Case"}));
  expect(document.querySelector("th[aria-sort]")?.getAttribute("aria-sort")).toBe("descending");
  await user.click(screen.getByRole("link", {name: /Clear search/}));
  expect(location.hash).toBe("#/");
  expect(server.calls.every(call => call.path === "/api/cases")).toBe(true);
});

it("limits each page and returns to page one on a new search", async () => {
  const cases = Array.from({length: 52}, (_, i) => ({...queue[0]!, case_id: "ID-" + i}));
  fakeServer().override(() => reply({cases}));
  const user = open("#/");
  await user.click(await screen.findByRole("button", {name: "Next page"}));
  expect(screen.getAllByRole("row")).toHaveLength(3);
  await user.type(screen.getByRole("searchbox"), "ID-41");
  expect(screen.getByRole("link", {name: "ID-41"})).toBeTruthy();
  expect(location.hash).not.toContain("page");
});

it("keeps the ticket window separate and only links visible observations", async () => {
  fakeServer();
  const user = open("#/cases/CASE-02");
  const chart = await screen.findByRole("region", {name: "Access timeline"});
  const times = [...chart.querySelectorAll("time")].map(t => t.textContent);
  expect(times).toEqual(["09:00:00", "09:04:00", "09:30:00", "09:42:00", "09:45:00"]);
  await user.click(within(chart).getByRole("button", {name: /Snapshot/}));
  expect(document.activeElement?.id).toBe("record-S28");
  const earlier = moments(evidence["CASE-02@" + AT_0942]!);
  expect(earlier.points.some(p => p.record?.ref === "S28")).toBe(false);
  const same = evidence["CASE-02@" + AT_0945]!;
  expect(moments({...same, records: [...same.records, ...same.records]}).interval).toBeUndefined();
});

it("keeps exact order even across a millisecond boundary and different offsets", () => {
  const a = toCutoff("2026-12-10 09:42:01.000999", "+05:00")!;
  expect(a).toBe("2026-12-10T09:42:01.000999+05:00");
  expect(compareTime(a, "2026-12-10T04:42:01.001Z")).toBe(-1);
  expect(compareTime(a, "2026-12-10T04:42:01.000998Z")).toBe(1);
});

it("opens the printable export only after reveal and keeps its cutoff and version", async () => {
  const server = fakeServer();
  URL.createObjectURL = vi.fn(() => "blob:report");
  URL.revokeObjectURL = vi.fn();
  const link = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const user = open("#/cases/CASE-02");
  const show = await screen.findByRole("button", {name: "Show program recommendation"});
  expect(screen.queryByText("Download printable HTML")).toBeNull();
  await user.click(show);
  await user.click(await screen.findByText("Download printable HTML"));
  await waitFor(() => expect(link).toHaveBeenCalledTimes(1));
  const query = server.calls.find(call => call.path.endsWith("/report"))!.params;
  expect(Object.fromEntries(query)).toEqual({format:"html", version:"1", as_of: AT_0945});
  link.mockRestore();
});

it("keeps selected relationship and time when zooming", async () => {
  fakeServer();
  const hash = "#/cases/CASE-02/relationships?link=L4&as_of=" + encodeURIComponent(AT_0945);
  const user = open(hash);
  await user.click(await screen.findByRole("button", {name: "Zoom in"}));
  expect(screen.getByText("125%")).toBeTruthy();
  expect(location.hash).toBe(hash);
  expect(document.querySelectorAll(".node.lit")).toHaveLength(2);
});

it("submits original file bytes only after confirmation and handles conflicts explicitly", async () => {
  const request = vi.fn()
    .mockResolvedValueOnce(reply({error:{message:"Import as a new version to keep both."}}, 409))
    .mockResolvedValueOnce(reply({case_id:"TEST-01", version:2, status:"new_version"}));
  vi.stubGlobal("fetch", request);
  const user = open("#/import");
  const input = screen.getByLabelText(/JSON file/);
  await user.upload(input, new File([], "empty.json"));
  expect(screen.getByRole("alert").textContent).toContain("nonempty");
  const file = new File(["{}"], "case.json", {type:"application/json"});
  await user.upload(input, file);
  expect(request).not.toHaveBeenCalled();
  await user.click(screen.getByRole("checkbox"));
  await user.click(screen.getByText("Validate and import"));
  expect(request.mock.calls[0]![1].body).toBe(file);
  expect(request.mock.calls[0]![1].headers["X-Overstay-Client"]).toBe("1");
  const append = await screen.findByRole<HTMLButtonElement>("button", {name: "Append version"});
  expect(append.disabled).toBe(true);
  await user.click(screen.getByRole("checkbox"));
  await user.click(append);
  await screen.findByText("Import complete");
  expect(request.mock.calls[1]![0]).toBe("/api/cases?new_version=true");
});

it("offers keyboard navigation and labelled controls on import", async () => {
  const user = open("#/import");
  await user.click(screen.getByRole("button", {name: "Light theme"}));
  expect(document.documentElement.dataset.theme).toBe("light");
  await user.click(screen.getByRole("button", {name: "Collapse sidebar"}));
  expect(screen.getByRole("link", {name: "Queue"})).toBeTruthy();
  const result = await axe.run(document.body, {rules: {"color-contrast": {enabled:false}}});
  expect(result.violations.map(v => v.id)).toEqual([]);
});

it("asks before replacing unsaved reasoning with an older revision", async () => {
  fakeServer();
  const user = open("#/cases/CASE-02");
  const field = await screen.findByLabelText<HTMLTextAreaElement>(/Rationale/);
  await user.click(screen.getByRole("radio", {name:/VERIFY/}));
  await user.type(field, "Prior call");
  await user.click(screen.getByText("Save judgment"));
  const copy = await screen.findByText("Copy into draft");
  await user.type(field, "Current reasoning");
  await user.click(copy);
  expect(field.value).toBe("Current reasoning");
  await user.click(screen.getByText("Replace draft?"));
  expect(field.value).toBe("Prior call");
});
