import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { difference, nearest } from "./components/CompareView";
import { ReplayBar, toCutoff } from "./components/ReplayBar";
import { clock, zoneLabel } from "./format";
import { AT_0920, AT_0945, AT_0951, evidence, fakeServer, reply } from "./test/server";

const hashFor = (asOf: string) => `#/cases/CASE-18?as_of=${encodeURIComponent(asOf)}`;

function start(hash: string) {
  window.location.hash = hash;
  return { user: userEvent.setup(), view: render(<App />) };
}

const ready = () => screen.findByRole("heading", { name: "Evidence in time order" });
const button = (name: RegExp | string) => screen.getByRole("button", { name });
const record = (ref: string) => document.getElementById(`record-${ref}`);
const at = (clock: string) =>
  waitFor(() =>
    expect(document.querySelector(".cutoff")!.textContent).toContain(`2026-12-10 ${clock}`),
  );

async function goTo(user: ReturnType<typeof userEvent.setup>, value: string) {
  const input = screen.getByLabelText("Go to time");
  await user.clear(input);
  await user.type(input, value);
  await user.click(button("Go"));
}

async function reveal(user: ReturnType<typeof userEvent.setup>) {
  await user.click(button("Show program recommendation"));
  await screen.findByText("Limits of this recommendation");
}

const verdict = () => document.querySelector(".verdict")!.textContent;

describe("replay helpers", () => {
  it("shows a fraction of a second only when there is one", () => {
    expect(clock("2026-12-10T09:42:02+05:00")).toBe("09:42:02");
    expect(clock("2026-12-10T09:42:02.750000+05:00")).toBe("09:42:02.75");
    expect(clock("2026-12-10T09:42:02.000001Z")).toBe("09:42:02.000001");
    expect(zoneLabel("Z")).toBe("UTC");
    expect(zoneLabel("+05:00")).toBe("UTC+05:00");
  });

  it("does not move to an earlier cutoff when Go is pressed unchanged", async () => {
    const exact = "2026-12-10T09:42:02.750000+05:00";
    const onGo = vi.fn();
    const user = userEvent.setup();
    render(<ReplayBar asOf={exact} zone="+05:00" isDefault={false} step={async () => null} onGo={onGo} />);
    expect(document.querySelector(".cutoff")!.textContent).toContain("09:42:02.75");
    await user.click(button("Go"));
    expect(onGo).toHaveBeenCalledWith(exact);
  });

  it("builds a cutoff in the case's time zone", () => {
    expect(toCutoff("2026-12-10T09:45", "+05:00")).toBe(AT_0945);
    expect(toCutoff("2026-12-10T09:45:00", "Z")).toBe("2026-12-10T09:45:00Z");
    expect(toCutoff("", "+05:00")).toBeNull();
  });

  it("takes the nearest change from two timelines", () => {
    expect(nearest("next", [AT_0951, AT_0945])).toBe(AT_0945);
    expect(nearest("previous", [AT_0920, AT_0945])).toBe(AT_0945);
    expect(nearest("next", [null, null])).toBeNull();
  });

  it("describes how a record differs between timelines", () => {
    const late = evidence[`CASE-18@${AT_0951}`]!;
    const onTime = evidence[`CASE-01@${AT_0945}`]!;
    const removal = onTime.records.find((r) => r.kind === "event" && r.action === "removed")!;
    expect(difference(removal, evidence[`CASE-18@${AT_0945}`]!)).toBe("Only in this timeline");
    expect(difference(late.records[0]!, onTime)).toBeNull();
    expect(difference(removal, late)).toBe("Same log entry as R418; arrival time differs");
  });
});

describe("replay", () => {
  it("steps back and forward without ever showing a later record", async () => {
    fakeServer();
    const { user } = start(hashFor(AT_0951));
    await ready();
    expect(record("R418")).not.toBeNull();

    await user.click(button(/Previous change/));
    await at("09:50:00");
    await user.click(button(/Previous change/));
    await at("09:30:00");
    await ready();
    expect(record("R418")).toBeNull();
    expect(document.body.textContent).not.toContain("R418");
    expect(screen.queryByText(/Newly visible/)).toBeNull();

    await user.click(button(/Next change/));
    await at("09:50:00");
    await ready();
    expect(record("R418")!.textContent).toContain("New");
    expect(record("R418")!.textContent).toContain("Happened 09:26:00 · arrived 09:50:00");
    expect(screen.getByText("Newly visible since 09:30:00: R418")).toBeTruthy();

    await user.click(button(/Next change/));
    expect(await screen.findByText("Nothing more changes after this time.")).toBeTruthy();
  });

  it("jumps to the start, resets and accepts a typed time", async () => {
    fakeServer();
    const { user } = start("#/cases/CASE-18");
    await ready();
    await user.click(button(/Start/));
    await at("08:55:00");
    await ready();
    expect(record("E401")).toBeNull();
    await user.click(button("Reset"));
    await at("09:45:00");
    expect(window.location.hash).toBe("#/cases/CASE-18");
    await goTo(user, "2026-12-10T09:20:00");
    await at("09:20:00");
    expect(window.location.hash).toBe(hashFor(AT_0920));
  });

  it("shows WATCH, VERIFY, CLOSE and traces the change to one record", async () => {
    fakeServer();
    const { user } = start(hashFor(AT_0920));
    await ready();
    await reveal(user);
    expect(verdict()).toContain("WATCH");

    await goTo(user, "2026-12-10T09:45:00");
    await at("09:45:00");
    await ready();
    expect(document.querySelector(".verdict")).toBeNull();
    await reveal(user);
    expect(verdict()).toContain("VERIFY");

    await goTo(user, "2026-12-10T09:51:00");
    await at("09:51:00");
    await ready();
    await reveal(user);
    expect(verdict()).toContain("CLOSE");
    const change = document.querySelector<HTMLElement>(".change")!;
    expect(change.textContent).toContain("At 09:45:00 it was ? VERIFY");
    expect(within(change).getByRole("button", { name: "Show record R418" })).toBeTruthy();

    // Going back must not carry the later answer along.
    await goTo(user, "2026-12-10T09:20:00");
    await at("09:20:00");
    await ready();
    await reveal(user);
    expect(verdict()).toContain("WATCH");
    expect(document.querySelector(".change")).toBeNull();
    expect(document.body.textContent).not.toContain("R418");
  });

  it("keeps each moment's draft and judgments apart", async () => {
    fakeServer();
    const { user } = start("#/cases/CASE-18");
    await ready();
    await user.click(screen.getByRole("radio", { name: /VERIFY/ }));
    await user.type(screen.getByRole("textbox", { name: /Rationale/ }), "No removal yet.");
    await user.click(button("Save judgment"));
    await screen.findByText("Saved as revision 1.");
    await user.type(screen.getByRole("textbox", { name: /Rationale/ }), "Unsaved thought.");

    await goTo(user, "2026-12-10T09:20:00");
    await at("09:20:00");
    await ready();
    expect(document.body.textContent).not.toContain("No removal yet.");
    expect(screen.queryByDisplayValue("Unsaved thought.")).toBeNull();

    await goTo(user, "2026-12-10T09:51:00");
    await at("09:51:00");
    await ready();
    expect(await screen.findByText("No removal yet.")).toBeTruthy();
    const link = screen.getByRole("link", { name: "Show the evidence at 09:45:00" });
    await user.click(link);
    await at("09:45:00");
    await ready();
    expect(screen.getByDisplayValue("Unsaved thought.")).toBeTruthy();
  });

  it("ignores a slow answer for a cutoff that was left behind", async () => {
    const server = fakeServer();
    let release: (response: Response) => void = () => {};
    server.override((c) =>
      c.path === "/api/cases/CASE-18" && c.params.get("as_of") === AT_0951
        ? new Promise<Response>((resolve) => (release = resolve))
        : undefined,
    );
    const { user } = start(hashFor(AT_0951));
    await screen.findByText("Loading the case…");
    await act(async () => {
      window.location.hash = hashFor(AT_0920);
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    await ready();
    await act(async () => release(reply(evidence[`CASE-18@${AT_0951}`])));
    expect(record("R418")).toBeNull();
    await at("09:20:00");
    await user.tab();
  });
});

describe("compare", () => {
  const hash = (asOf: string) =>
    `#/compare?a=CASE-01&b=CASE-18&as_of=${encodeURIComponent(asOf)}`;
  const timeline = (name: string) =>
    screen.findByRole("region", { name: new RegExp(`Timeline ${name}`) });

  it("keeps two timelines apart and marks the record that differs", async () => {
    fakeServer();
    const { user, view } = start(hash(AT_0945));
    const onTime = await timeline("A");
    const late = await timeline("B");
    expect(onTime.textContent).toContain("R402");
    expect(late.textContent).not.toContain("R4");
    expect(within(onTime).getByText("Only in this timeline")).toBeTruthy();
    expect(document.querySelector(".verdict")).toBeNull();

    await user.click(within(onTime).getByRole("button", { name: /Show recommendation/ }));
    await user.click(within(late).getByRole("button", { name: /Show recommendation/ }));
    await waitFor(() => expect(document.querySelectorAll(".verdict")).toHaveLength(2));
    expect(onTime.querySelector(".verdict")!.textContent).toContain("CLOSE");
    expect(late.querySelector(".verdict")!.textContent).toContain("VERIFY");

    const result = await axe.run(view.container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(result.violations.map((v) => v.id)).toEqual([]);
  });

  it("asks for both timelines first", async () => {
    fakeServer();
    const { user } = start("#/compare?a=CASE-01");
    expect(await screen.findByText("Choose both timelines.")).toBeTruthy();
    await user.selectOptions(screen.getByLabelText("Timeline B"), "CASE-18");
    expect(await timeline("B")).toBeTruthy();
  });
});
