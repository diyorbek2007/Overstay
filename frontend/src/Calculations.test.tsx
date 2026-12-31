import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { StrictMode } from "react";
import { describe, expect, it } from "vitest";
import { App } from "./App";
import { failure, fakeServer, type Call } from "./test/server";

/** Everything below these two addresses calculates; the two addresses themselves only list options. */
const calculations = (calls: Call[]) =>
  calls.filter((c) => /^\/api\/(capacity|experiments)\/./.test(c.path));
const paths = (calls: Call[]) => calculations(calls).map((c) => c.path.replace("/api/", ""));

function start(hash: string) {
  window.location.hash = hash;
  return { user: userEvent.setup(), view: render(<App />) };
}

const run = () => screen.findByRole("button", { name: "Run" });
const openDataset = () => screen.findByRole("button", { name: "Open dataset" });
const compare = { name: "Compare with what truly happened" };
const schedules = () => screen.findByRole("heading", { name: "Same requests, two orders" });
const results = () => screen.findByRole("heading", { name: "Results" });
const go = (hash: string) => act(async () => void (window.location.hash = hash));
const move = (way: "back" | "forward") =>
  act(async () => {
    const arrived = new Promise((resolve) => window.addEventListener("hashchange", resolve, { once: true }));
    window.history[way]();
    await arrived;
  });

describe("calculations start with a click", () => {
  it.each([
    "#/capacity?data=seed-11",
    "#/capacity?data=seed-11&analysts=2&shift_minutes=240&item=ROUTINE-2",
    "#/capacity?data=seed-4711",
    "#/capacity?data=sample&analysts=20",
    "#/experiments?data=seed-11",
    "#/experiments?data=seed-11&results=1&item=ITEM-5",
  ])("opening %s calculates nothing", async (hash) => {
    const server = fakeServer();
    start(hash);
    await (hash.startsWith("#/capacity") ? run() : openDataset());
    expect(paths(server.calls)).toEqual([]);
    expect(screen.getByText(/Nothing (has been|is) calculated/)).toBeTruthy();
  });

  it("changing the address of an open page calculates nothing either", async () => {
    const server = fakeServer();
    start("#/import");
    for (const seed of [1, 2, 3]) {
      await go(`#/capacity?data=seed-${seed}`);
      await run();
      await go(`#/experiments?data=seed-${seed}&results=1`);
      await openDataset();
    }
    expect(paths(server.calls)).toEqual([]);
  });

  it("only the two small examples open at once", async () => {
    const server = fakeServer();
    start("#/capacity");
    await schedules();
    await go("#/experiments");
    await screen.findByRole("link", compare);
    expect(paths(server.calls)).toEqual(["capacity/exercise", "experiments/sample"]);
  });

  it("renders an example twice in development, but calculates it once", async () => {
    const server = fakeServer();
    window.location.hash = "#/capacity";
    render(<StrictMode><App /></StrictMode>);
    await schedules();
    await go("#/experiments?data=sample&results=1");
    await results();
    expect(paths(server.calls)).toEqual([
      "capacity/exercise", "experiments/sample", "experiments/sample/comparison",
    ]);
  });

  it("sends every calculation as a request that another website cannot make", async () => {
    const server = fakeServer();
    const { user } = start("#/experiments?data=sample&results=1&item=ITEM-5");
    await screen.findByRole("heading", { name: "ITEM-5: every step" });
    await user.click(screen.getByRole("button", { name: /Download comparison/ }));
    await go("#/capacity?item=ROUTINE-2");
    await screen.findByRole("heading", { name: /from request to review/ });
    await user.click(screen.getByRole("button", { name: /Download simulation/ }));
    const calls = calculations(server.calls);
    expect(calls).toHaveLength(7);
    for (const call of calls) {
      expect(call.method, call.path).toBe("POST");
      expect(call.headers, call.path).toMatchObject({
        "Content-Type": "application/json", "X-Overstay-Client": "1",
      });
    }
  });
});

describe("capacity, step by step", () => {
  it("fills in what the address says and calculates that after Run", async () => {
    const server = fakeServer();
    const { user } = start("#/capacity?data=seed-11&analysts=3&waiting_limit=10080&item=ROUTINE-2");
    const button = await run();
    expect(screen.getByRole<HTMLInputElement>("spinbutton", { name: /^Analysts/ }).value).toBe("3");
    expect(screen.getByRole<HTMLInputElement>("spinbutton", { name: /Days before/ }).value).toBe("7");
    await user.click(button);
    await screen.findByRole("heading", { name: "ROUTINE-2: from request to review" });
    const [simulation, item] = calculations(server.calls);
    expect(paths(server.calls)).toEqual(["capacity/seed-11", "capacity/seed-11/items/ROUTINE-2"]);
    for (const call of [simulation!, item!])
      expect(Object.fromEntries(call.params)).toMatchObject({ analysts: "3", waiting_limit: "10080" });
  });

  it("names a dataset that is not in the list", async () => {
    const server = fakeServer();
    const { user } = start("#/capacity?data=seed-4711");
    const button = await run();
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Cases" }).value).toBe("seed-4711");
    await user.click(button);
    await waitFor(() => expect(paths(server.calls)).toEqual(["capacity/seed-4711"]));
  });

  it("starts one calculation for a double click and keeps the keyboard on Run", async () => {
    const server = fakeServer();
    const { user } = start("#/capacity?data=seed-11");
    await user.dblClick(await run());
    await schedules();
    expect(paths(server.calls)).toEqual(["capacity/seed-11"]);
    // The completed address has built the form anew.
    expect(window.location.hash).toContain("analysts=1");
    expect(document.activeElement).toBe(await run());
  });

  it("finds earlier results again with Back and Forward", async () => {
    const server = fakeServer();
    const { user } = start("#/capacity?data=seed-11");
    const steps = window.history.length;
    await user.click(await run());
    await schedules();
    expect(window.history.length).toBe(steps);
    const analysts = screen.getByRole("spinbutton", { name: /^Analysts/ });
    await user.clear(analysts);
    await user.type(analysts, "2");
    await user.click(await run());
    await waitFor(() => expect(window.location.hash).toContain("analysts=2"));
    await schedules();
    expect(window.history.length).toBe(steps + 1);
    expect(calculations(server.calls)).toHaveLength(2);

    await move("back");
    expect(window.location.hash).toContain("analysts=1");
    expect(await schedules()).toBeTruthy();
    await move("forward");
    expect(window.location.hash).toContain("analysts=2");
    expect(await schedules()).toBeTruthy();
    expect(calculations(server.calls)).toHaveLength(2);
  });

  it("keeps the result while another page is open, but not after a reload", async () => {
    const server = fakeServer();
    const { user } = start("#/capacity?data=seed-11");
    await user.click(await run());
    await schedules();
    const address = window.location.hash;
    await user.click(screen.getByRole("link", { name: "Queue" }));
    await screen.findByRole("link", { name: "CASE-02" });
    await go(address);
    await schedules();
    expect(calculations(server.calls)).toHaveLength(1);

    cleanup(); // A reload starts the page from its address alone.
    render(<App />);
    await run();
    expect(screen.queryByRole("heading", { name: "Same requests, two orders" })).toBeNull();
    expect(calculations(server.calls)).toHaveLength(1);
  });

  it("can be cancelled, ignores a late answer and starts again", async () => {
    const server = fakeServer();
    const answers: ((response: Response) => void)[] = [];
    server.override((call) =>
      call.path === "/api/capacity/seed-11" ? new Promise<Response>((resolve) => answers.push(resolve)) : undefined,
    );
    const { user } = start("#/capacity?data=seed-11");
    await user.click(await run());
    expect(screen.getByText("Calculating the simulation…").getAttribute("role")).toBe("status");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText(/Stopped/)).toBeTruthy();
    expect(document.activeElement).toBe(await run());
    await act(async () => answers[0]!(failure(500, "x", "Too late.")));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText(/Stopped/)).toBeTruthy();

    server.restore();
    await user.click(await run());
    await schedules();
    expect(calculations(server.calls)).toHaveLength(2);
  });

  it("reports a failure and tries again on request only", async () => {
    const server = fakeServer();
    server.override((call) => (call.path === "/api/capacity/seed-11" ? failure(500, "x", "It broke.") : undefined));
    const { user } = start("#/capacity?data=seed-11");
    await user.click(await run());
    expect((await screen.findByRole("alert")).textContent).toContain("It broke.");
    expect(calculations(server.calls)).toHaveLength(1);
    server.restore();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await schedules();
    expect(calculations(server.calls)).toHaveLength(2);
  });

  it("does not ask again and again when an example fails", async () => {
    const server = fakeServer();
    server.override((call) => (call.path === "/api/capacity/exercise" ? failure(500, "x", "It broke.") : undefined));
    start("#/capacity");
    await screen.findByRole("alert");
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 50))));
    expect(calculations(server.calls)).toHaveLength(1);
  });
});

describe("experiments, step by step", () => {
  it("opens a dataset, then compares, then goes back without calculating again", async () => {
    const server = fakeServer();
    const { user } = start("#/experiments?data=seed-11");
    await user.click(await openDataset());
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Data" }));
    await user.click(await screen.findByRole("link", compare));
    await results();
    expect(paths(server.calls)).toEqual(["experiments/seed-11", "experiments/seed-11/comparison"]);
    await move("back");
    expect(await screen.findByRole("link", compare)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Results" })).toBeNull();
    await move("forward");
    await results();
    expect(calculations(server.calls)).toHaveLength(2);
  });

  it("treats a choice in the list as a request for that dataset", async () => {
    const server = fakeServer();
    const { user } = start("#/experiments");
    await screen.findByRole("link", compare);
    await user.selectOptions(screen.getByRole("combobox", { name: "Dataset" }), "seed-11");
    await screen.findByRole("link", compare);
    expect(window.location.hash).toBe("#/experiments?data=seed-11");
    expect(paths(server.calls)).toEqual(["experiments/sample", "experiments/seed-11"]);
  });

  it("shows everything an address asks for after one click", async () => {
    const server = fakeServer();
    const { user } = start("#/experiments?data=seed-11&results=1&item=ITEM-5");
    await user.click(await openDataset());
    await screen.findByRole("heading", { name: "ITEM-5: every step" });
    expect(paths(server.calls)).toEqual([
      "experiments/seed-11", "experiments/seed-11/comparison", "experiments/seed-11/items/ITEM-5",
    ]);
  });

  it("does not compare because an address says so after the dataset was opened", async () => {
    const server = fakeServer();
    const { user } = start("#/experiments?data=seed-11");
    await user.click(await openDataset());
    await screen.findByRole("link", compare);
    await go("#/experiments?data=seed-11&results=1");
    expect(paths(server.calls)).toEqual(["experiments/seed-11"]);
    await user.click(await screen.findByRole("link", compare));
    await results();
    expect(calculations(server.calls)).toHaveLength(2);
  });

  it("can be cancelled while it compares", async () => {
    const server = fakeServer();
    server.override((call) => (call.path.endsWith("/comparison") ? new Promise<Response>(() => {}) : undefined));
    const { user } = start("#/experiments?data=seed-11");
    await user.click(await openDataset());
    await user.click(await screen.findByRole("link", compare));
    await screen.findByText("Calculating the comparison…");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByText("Calculating the comparison…")).toBeNull();
    server.restore();
    await user.click(await screen.findByRole("link", compare));
    await results();
    expect(calculations(server.calls)).toHaveLength(3);
  });
});

it.each([
  ["#/capacity?data=seed-11", run],
  ["#/experiments?data=seed-11&results=1", openDataset],
])("has no automated accessibility violations before the click on %s", async (hash, button) => {
  fakeServer();
  const { view } = start(hash);
  await button();
  const checked = await axe.run(view.container, { rules: { "color-contrast": { enabled: false } } });
  expect(checked.violations.map((v) => v.id)).toEqual([]);
  expect(within(view.container).queryByRole("alert")).toBeNull();
});
