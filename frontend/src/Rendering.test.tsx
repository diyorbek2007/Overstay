import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { App } from "./App";
import { when } from "./format";
import { AT_0945, evidence, fakeServer, reply } from "./test/server";

// Every rendered record writes its times, so these calls count how much was rendered.
vi.mock("./format", async (original) => {
  const real = await original<typeof import("./format")>();
  return { ...real, when: vi.fn(real.when) };
});

const RECORDS = 300;

async function openLargeCase() {
  const base = evidence[`CASE-02@${AT_0945}`]!;
  const event = base.records.find((record) => record.kind === "event")!;
  const records = Array.from({ length: RECORDS }, (_, n) => ({ ...event, ref: `E${n}` }));
  fakeServer().override((call) =>
    call.method === "GET" && call.path === "/api/cases/CASE-02"
      ? reply({ ...base, records })
      : undefined,
  );
  window.location.hash = "#/cases/CASE-02";
  render(<App />);
  await screen.findByRole("checkbox", { name: `Cite E${RECORDS - 1}` });
  await screen.findByText("None recorded up to this time.");
  vi.mocked(when).mockClear();
  return userEvent.setup();
}

it("does not render the evidence again for each letter of the rationale", async () => {
  const user = await openLargeCase();
  await user.type(screen.getByRole("textbox", { name: /Rationale/ }), "Still there");
  expect(vi.mocked(when).mock.calls.length).toBeLessThan(RECORDS);
});

it("renders only the record whose citation changed", async () => {
  const user = await openLargeCase();
  const box = screen.getByRole<HTMLInputElement>("checkbox", { name: "Cite E7" });
  await user.click(box);
  expect(box.checked).toBe(true);
  expect(screen.getByRole("button", { name: "Remove citation E7" })).toBeTruthy();
  expect(vi.mocked(when).mock.calls.length).toBeLessThan(20);
  await user.click(box);
  expect(box.checked).toBe(false);
  expect(screen.queryByRole("button", { name: "Remove citation E7" })).toBeNull();
});

it("keeps every record of a long case in the page", async () => {
  await openLargeCase();
  expect(document.querySelectorAll("ol.evidence.long > li")).toHaveLength(RECORDS);
});
