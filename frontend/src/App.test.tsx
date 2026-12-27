import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { AT_0942, AT_0945, evidence, failure, fakeServer, queue, reply } from "./test/server";

const PROGRAM_WORDS = /ESCALATE|MEMBER_OBSERVED|recommended|Controlling record/;

function start(hash = "#/") {
  window.location.hash = hash;
  return { user: userEvent.setup(), view: render(<App />) };
}

const go = (hash: string) =>
  act(async () => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });

const caseReady = () => screen.findByRole("heading", { name: "Evidence in time order" });

async function fillJudgment(user: ReturnType<typeof userEvent.setup>, rationale: string) {
  await user.click(screen.getByRole("radio", { name: /VERIFY/ }));
  await user.type(screen.getByRole("textbox", { name: /Rationale/ }), rationale);
}

const save = () => screen.getByRole("button", { name: /Save judgment|Retry save|Saving/ });

async function axeViolations(container: Element) {
  const result = await axe.run(container, {
    // jsdom computes no colours; contrast is checked in contrast.test.ts.
    rules: { "color-contrast": { enabled: false } },
  });
  return result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`);
}

describe("queue", () => {
  it("lists cases with their facts and no program recommendation", async () => {
    fakeServer();
    start();
    const table = await screen.findByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(8);
    const row = within(table).getByRole("row", { name: /CASE-02/ });
    expect(row.textContent).toContain("BRANCH-PC07");
    expect(row.textContent).toContain("field.tech");
    expect(row.textContent).toContain("09:30:00");
    expect(row.textContent).toContain("Not reviewed");
    expect(document.body.textContent).not.toMatch(PROGRAM_WORDS);
    expect(document.body.textContent).not.toMatch(/CLOSE|WATCH|VERIFY/);
  });

  it("searches, filters and offers a way out of an empty result", async () => {
    fakeServer();
    const { user } = start();
    await screen.findByRole("table");
    await user.type(screen.getByRole("searchbox"), "case-18");
    expect(screen.getByText("1 of 7 cases")).toBeTruthy();
    expect(window.location.hash).toBe("#/?q=case-18");
    await user.type(screen.getByRole("searchbox"), "zzz");
    expect(screen.getByText(/No case matches/)).toBeTruthy();
    await user.click(screen.getByRole("link", { name: /Clear search/ }));
    await waitFor(() => expect(screen.getByText("7 of 7 cases")).toBeTruthy());
    await user.selectOptions(screen.getByLabelText("Review state"), "reviewed");
    expect(screen.getByText("0 of 7 cases")).toBeTruthy();
  });

  it("explains how to load samples when there are no cases", async () => {
    fakeServer().override(() => reply({ cases: [] }));
    start();
    expect(await screen.findByText("No cases yet")).toBeTruthy();
    expect(screen.getByText(/db load-samples/)).toBeTruthy();
  });

  it("names stored cases it cannot read and still lists the others", async () => {
    fakeServer().override((call) =>
      call.path === "/api/cases" ? reply({ cases: queue, unreadable: ["OLD-1"] }) : undefined,
    );
    start();
    expect(await screen.findByText(/cannot read the stored evidence: OLD-1/)).toBeTruthy();
    expect(screen.getByText("7 of 7 cases")).toBeTruthy();
  });

  it("says when the service is unavailable and recovers on retry", async () => {
    const server = fakeServer();
    server.override(() => Promise.reject(new TypeError("connection refused")));
    const { user } = start();
    expect((await screen.findByRole("alert")).textContent).toContain("Cannot reach the local service");
    server.restore();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("table")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("returns to the same search and row after opening a case", async () => {
    fakeServer();
    const { user } = start();
    await screen.findByRole("table");
    await user.type(screen.getByRole("searchbox"), "case-02");
    await user.click(screen.getByRole("link", { name: "CASE-02" }));
    await caseReady();
    const back = screen.getByRole("link", { name: /Back to queue/ });
    expect(back.getAttribute("href")).toBe("#/?q=case-02");
    await user.click(back);
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("link", { name: "CASE-02" })),
    );
    expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe("case-02");
  });
});

describe("case view", () => {
  it("does not report absence when a complete list contains an unidentified account", async () => {
    const base = evidence[`CASE-02@${AT_0945}`]!;
    const records = base.records.map((record) =>
      record.kind === "snapshot" ? { ...record, members: [{ sid: null, name: "unknown" }] } : record,
    );
    fakeServer().override((call) =>
      call.path === "/api/cases/CASE-02" ? reply({ ...base, records }) : undefined,
    );
    start("#/cases/CASE-02");
    await caseReady();
    const snapshot = document.getElementById("record-S28")!;
    expect(snapshot.textContent).toContain("membership uncertain for field.tech");
    expect(snapshot.textContent).not.toContain("Does not list");
    expect(snapshot.textContent).not.toMatch(PROGRAM_WORDS);
    expect(document.querySelector(".verdict")).toBeNull();
  });

  it("shows ordered evidence without any recommendation until asked", async () => {
    const server = fakeServer();
    const { user } = start("#/cases/CASE-02");
    await caseReady();
    const list = document.querySelector("ol.evidence")!;
    const refs = [...list.querySelectorAll("code.ref")].map((e) => e.textContent);
    expect(refs).toEqual(evidence[`CASE-02@${AT_0945}`]!.records.map((r) => r.ref));
    expect(document.body.textContent).not.toMatch(/MEMBER_OBSERVED|Controlling record|12m 00s/);
    expect(server.calls.some((c) => c.path.endsWith("/evaluations"))).toBe(false);

    await user.click(screen.getByRole("button", { name: "Show program recommendation" }));
    expect(await screen.findByText("MEMBER_OBSERVED_AFTER_EXPIRY")).toBeTruthy();
    expect(screen.getByText(/12m 00s \(720 seconds\)/)).toBeTruthy();
    const controlling = document.getElementById("record-S28")!;
    expect(controlling.textContent).toContain("Controlling record");
    await user.click(screen.getAllByRole("button", { name: "Show record S28" })[0]!);
    expect(document.activeElement).toBe(controlling);
    const post = server.calls.find((c) => c.path.endsWith("/evaluations"))!;
    expect(post.params.get("as_of")).toBe(AT_0945);
    expect(post.headers["X-Overstay-Client"]).toBe("1");
  });

  it("shows nothing that had not arrived at an earlier cutoff", async () => {
    fakeServer();
    start(`#/cases/CASE-02?as_of=${encodeURIComponent(AT_0942)}`);
    await caseReady();
    expect(document.getElementById("record-S28")).toBeNull();
    expect(document.body.textContent).not.toContain("S28");
    expect(screen.getByText("No membership snapshot has arrived by this time.")).toBeTruthy();
  });

  it("requires a call and a reason, then saves cited records once", async () => {
    const server = fakeServer();
    const { user } = start("#/cases/CASE-02");
    await caseReady();
    await user.click(save());
    expect(screen.getByText("Choose your call.")).toBeTruthy();
    expect(server.saves()).toHaveLength(0);

    await user.click(screen.getByRole("checkbox", { name: "Cite S28" }));
    await fillJudgment(user, "S28 lists the account after 09:30.");
    await user.dblClick(save());
    expect(await screen.findByText("Saved as revision 1.")).toBeTruthy();
    expect(server.saves()).toHaveLength(1);
    expect(server.saves()[0]!.body).toMatchObject({
      action: "VERIFY",
      cited_refs: ["S28"],
      as_of: AT_0945,
      evidence_version: 1,
    });
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: /Rationale/ }).value).toBe("");
    expect(await screen.findByText(/judged as of 09:45:00/)).toBeTruthy();
  });

  it("keeps the text after a failed save and retries with the same request id", async () => {
    const server = fakeServer();
    const { user } = start("#/cases/CASE-02");
    await caseReady();
    await fillJudgment(user, "First attempt.");
    server.override((c) =>
      c.method === "POST" ? Promise.reject(new TypeError("offline")) : undefined,
    );
    await user.click(save());
    expect((await screen.findByRole("alert")).textContent).toContain("Your text is still here.");
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: /Rationale/ }).value).toBe(
      "First attempt.",
    );
    server.restore();
    await user.click(screen.getByRole("button", { name: "Retry save" }));
    expect(await screen.findByText("Saved as revision 1.")).toBeTruthy();
    const [first, second] = server.saves();
    expect((second!.body as { request_id: string }).request_id).toBe(
      (first!.body as { request_id: string }).request_id,
    );
    expect(server.reviews).toHaveLength(1);
  });

  it("shows a server validation message without losing the draft", async () => {
    const server = fakeServer();
    server.override((c) =>
      c.method === "POST" ? failure(422, "input_error", "cites a record that is not visible") : undefined,
    );
    const { user } = start("#/cases/CASE-02");
    await caseReady();
    await fillJudgment(user, "Keep me.");
    await user.click(save());
    expect((await screen.findByRole("alert")).textContent).toContain("cites a record that is not visible");
    expect(screen.getByDisplayValue("Keep me.")).toBeTruthy();
  });

  it("keeps a draft per case across navigation and a reload", async () => {
    fakeServer();
    const { user, view } = start("#/cases/CASE-02");
    await caseReady();
    await fillJudgment(user, "Only for case two.");
    await go("#/cases/CASE-01");
    await caseReady();
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: /Rationale/ }).value).toBe("");
    view.unmount();
    window.location.hash = "#/cases/CASE-02";
    render(<App />);
    await caseReady();
    expect(screen.getByDisplayValue("Only for case two.")).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("radio", { name: /VERIFY/ }).checked).toBe(true);
  });

  it("shows saved revisions after a reload", async () => {
    fakeServer();
    const { user, view } = start("#/cases/CASE-02");
    await caseReady();
    await fillJudgment(user, "Persisted reason.");
    await user.click(save());
    await screen.findByText("Saved as revision 1.");
    view.unmount();
    render(<App />);
    expect(await screen.findByText("Persisted reason.")).toBeTruthy();
  });

  it("drops a late answer for a case that is no longer open", async () => {
    const server = fakeServer();
    let release: (response: Response) => void = () => {};
    server.override((c) =>
      c.path === "/api/cases/CASE-02"
        ? new Promise<Response>((resolve) => (release = resolve))
        : undefined,
    );
    start("#/cases/CASE-02");
    await go("#/cases/CASE-01");
    await caseReady();
    await act(async () => release(reply(evidence[`CASE-02@${AT_0945}`])));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("CASE-01");
    expect(document.getElementById("record-S28")).toBeNull();
  });

  it("does not carry one case's recommendation to another", async () => {
    fakeServer();
    const { user } = start("#/cases/CASE-02");
    await caseReady();
    await user.click(screen.getByRole("button", { name: "Show program recommendation" }));
    await screen.findByText("MEMBER_OBSERVED_AFTER_EXPIRY");
    await go("#/cases/CASE-01");
    await caseReady();
    expect(screen.getByRole("button", { name: "Show program recommendation" })).toBeTruthy();
    expect(document.body.textContent).not.toContain("MEMBER_OBSERVED_AFTER_EXPIRY");
  });

  it("downloads the Markdown report for the same cutoff", async () => {
    const server = fakeServer();
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    const { user } = start("#/cases/CASE-02");
    await caseReady();
    expect(screen.queryByRole("button", { name: /Markdown report/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Show program recommendation" }));
    await user.click(await screen.findByRole("button", { name: /Markdown report/ }));
    expect(await screen.findByText("Report downloaded.")).toBeTruthy();
    const call = server.calls.find((c) => c.path.endsWith("/report"))!;
    expect(call.params.get("format")).toBe("markdown");
    expect(call.params.get("as_of")).toBe(AT_0945);
    clicked.mockRestore();
  });

  it("shows a ticket that names no host, and says so", async () => {
    const data = structuredClone(evidence[`CASE-02@${AT_0945}`]!);
    for (const record of data.records) if (record.kind === "ticket") record.host = null;
    fakeServer().override((call) => (call.path === "/api/cases/CASE-02" ? reply(data) : undefined));
    start("#/cases/CASE-02");
    await caseReady();
    expect(screen.getByText("CHG-184-r1 does not identify the host.")).toBeTruthy();
    expect(screen.getByText("Not identified in the record")).toBeTruthy();
    expect(screen.queryByText("Different host")).toBeNull();
  });

  it("keeps two contradictory records that share a reference apart", async () => {
    const data = structuredClone(evidence[`CASE-02@${AT_0945}`]!);
    data.records.push(structuredClone(data.records.at(-1)!));
    fakeServer().override((call) => (call.path === "/api/cases/CASE-02" ? reply(data) : undefined));
    const complaint = vi.spyOn(console, "error").mockImplementation(() => {});
    start("#/cases/CASE-02");
    await caseReady();
    const ref = data.records.at(-1)!.ref;
    expect(document.querySelectorAll(`[id="record-${ref}"]`)).toHaveLength(1);
    expect(screen.getAllByRole("checkbox", { name: `Cite ${ref}` })).toHaveLength(2);
    expect(complaint).not.toHaveBeenCalled();
    complaint.mockRestore();
  });

  it("renders record text as text, with control characters removed", async () => {
    const server = fakeServer();
    const hostile = structuredClone(evidence[`CASE-02@${AT_0945}`]!);
    const ticket = hostile.records.find((r) => r.kind === "ticket")!;
    if (ticket.kind === "ticket")
      ticket.reason_text = "<img src=x onerror=alert(1)> \u202Egnp.exe [x](javascript:1)";
    server.override((c) => (c.path === "/api/cases/CASE-02" ? reply(hostile) : undefined));
    start("#/cases/CASE-02");
    await caseReady();
    const reason = screen.getByText(/onerror/);
    expect(reason.textContent).toBe("<img src=x onerror=alert(1)> ?gnp.exe [x](javascript:1)");
    expect(document.querySelector("main img")).toBeNull();
    expect(document.querySelector('a[href^="javascript"]')).toBeNull();
  });

  it("can be completed with the keyboard alone", async () => {
    const server = fakeServer();
    const { user } = start();
    await screen.findByRole("table");
    const tabTo = async (target: () => Element) => {
      for (let i = 0; i < 60 && document.activeElement !== target(); i++) await user.tab();
      expect(document.activeElement).toBe(target());
    };
    await tabTo(() => screen.getByRole("link", { name: "CASE-02" }));
    await user.keyboard("{Enter}");
    await caseReady();
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }));
    await tabTo(() => screen.getByRole("checkbox", { name: "Cite S28" }));
    await user.keyboard(" ");
    await tabTo(() => screen.getByRole("radio", { name: /CLOSE/ }));
    await user.keyboard("{ArrowDown}{ArrowDown}");
    await tabTo(() => screen.getByRole("textbox", { name: /Rationale/ }));
    await user.keyboard("Keyboard only.");
    await tabTo(save);
    await user.keyboard("{Enter}");
    expect(await screen.findByText("Saved as revision 1.")).toBeTruthy();
    expect(server.saves()[0]!.body).toMatchObject({ action: "VERIFY", cited_refs: ["S28"] });
    await tabTo(() => screen.getByRole("button", { name: "Show program recommendation" }));
    await user.keyboard("{Enter}");
    expect(await screen.findByText("MEMBER_OBSERVED_AFTER_EXPIRY")).toBeTruthy();
  });

  it("has no automated accessibility violations", async () => {
    fakeServer();
    const { user, view } = start();
    await screen.findByRole("table");
    expect(await axeViolations(view.container)).toEqual([]);
    await go("#/cases/CASE-02");
    await caseReady();
    await user.click(screen.getByRole("button", { name: "Show program recommendation" }));
    await screen.findByText("MEMBER_OBSERVED_AFTER_EXPIRY");
    await fillJudgment(user, "x");
    await user.click(save());
    await screen.findByText("Saved as revision 1.");
    expect(await axeViolations(view.container)).toEqual([]);
  });
});
