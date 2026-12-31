/** A small stand-in for the local API, answering with fixtures taken from the real service. */
import { vi } from "vitest";
import type {
  CapacityOptions,
  CapacityTrace,
  CaseEvidence,
  Comparison,
  Decision,
  ExperimentData,
  ExperimentOptions,
  ItemTrace,
  QueueCase,
  Relationships,
  Review,
  ReviewRequest,
  Simulation,
} from "../types";
import fixtures from "./fixtures.json";

export const queue = fixtures.queue as unknown as QueueCase[];
export const evidence = fixtures.evidence as unknown as Record<string, CaseEvidence>;
export const decisions = fixtures.decision as unknown as Record<string, Decision>;

export const relationships = fixtures.relationships as unknown as Record<string, Relationships>;

export const experiments = fixtures.experiments as unknown as {
  options: ExperimentOptions;
  data: ExperimentData;
  comparison: Comparison;
  items: Record<string, ItemTrace>;
};

export const capacity = fixtures.capacity as unknown as {
  options: CapacityOptions;
  exercise: Simulation;
  sample: Simulation;
  item: CapacityTrace;
};

export const steps = fixtures.steps as unknown as Record<string, Record<string, string | null>>;

export const AT_0920 = "2026-12-10T09:20:00+05:00";
export const AT_0951 = "2026-12-10T09:51:00+05:00";
export const AT_0945 = "2026-12-10T09:45:00+05:00";
export const AT_0942 = "2026-12-10T09:42:01+05:00";

export interface Call {
  method: string;
  path: string;
  params: URLSearchParams;
  headers: Record<string, string>;
  body?: unknown;
}

type Override = (call: Call) => Response | Promise<Response> | undefined;

export const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

export const failure = (status: number, code: string, message: string) =>
  reply({ error: { code, message } }, status);

/** Generated organizations get the small answers too: only their names matter to the page tests. */
const GENERATED = /^seed-\d+$/;
const byLink = () => failure(405, "method_not_allowed", "a calculation starts with POST");

function answerCapacity(name: string | undefined, item: string | undefined, call: Call) {
  if (!name) return reply(capacity.options);
  if (call.method !== "POST") return byLink();
  if (item) return item === capacity.item.case_id ? reply(capacity.item) : failure(422, "input_error", "no request for this case");
  if (call.params.get("format")) return new Response("# Analyst capacity simulation\n");
  if (name === "exercise") return reply(capacity.exercise);
  return name === "sample" || GENERATED.test(name)
    ? reply(capacity.sample)
    : failure(422, "input_error", "unknown data");
}

function answerExperiment(name: string | undefined, rest: string | undefined, call: Call) {
  if (!name) return reply(experiments.options);
  if (call.method !== "POST") return byLink();
  if (name !== "sample" && !GENERATED.test(name))
    return failure(422, "input_error", "use 'sample' or a name such as seed-11");
  if (!rest) return reply(experiments.data);
  if (rest === "comparison")
    return call.params.get("format")
      ? new Response("# Policy experiment\n")
      : reply(experiments.comparison);
  const item = experiments.items[rest.replace("items/", "")];
  return item ? reply(item) : failure(422, "input_error", "no such case in this dataset");
}

export function fakeServer() {
  const calls: Call[] = [];
  const reviews: (Review & { request_id: string })[] = [];
  const overrides: Override[] = [];

  function answer(call: Call): Response {
    const simulated = /^\/api\/capacity(?:\/([^/]+)(?:\/items\/(.+))?)?$/.exec(call.path);
    if (simulated) return answerCapacity(simulated[1], simulated[2], call);
    const experiment = /^\/api\/experiments(?:\/([^/]+)(?:\/(.+))?)?$/.exec(call.path);
    if (experiment) return answerExperiment(experiment[1], experiment[2], call);
    const match = /^\/api\/cases(?:\/([^/]+))?(?:\/([a-z]+))?$/.exec(call.path);
    const [, caseId, operation] = match ?? [];
    if (!match) return failure(404, "not_found", "no such operation");
    if (!caseId) return reply({ cases: queue });
    const header = queue.find((item) => item.case_id === caseId);
    if (!header) return failure(404, "not_found", "no such case or evidence version");
    const asOf = call.params.get("as_of") ?? header.default_as_of;
    const key = `${caseId}@${asOf}`;
    if (!operation)
      return evidence[key] ? reply(evidence[key]) : failure(404, "not_found", `no fixture ${key}`);
    if (operation === "step")
      return reply({ as_of: steps[key]?.[call.params.get("direction")!] ?? null });
    if (operation === "evaluations")
      return reply({
        evaluation_id: 1,
        evidence_version: 1,
        recorded_at: "2026-01-01T00:00:00Z",
        superseded_by: null,
        decision: decisions[key],
      });
    if (operation === "relationships")
      return call.params.get("format")
        ? new Response(`# Relationships ${key}\n`)
        : reply(relationships[key]);
    if (operation === "report") return new Response(`# Report ${key}\n`);
    if (operation === "reviews" && call.method === "GET")
      return reply({
        reviews: reviews.filter(
          (r) => r.case_id === caseId && Date.parse(r.as_of) <= Date.parse(asOf),
        ),
      });
    if (operation === "reviews") {
      const request = call.body as ReviewRequest;
      const existing = reviews.find((r) => r.request_id === request.request_id);
      if (existing) return reply(existing);
      const review = {
        ...request,
        review_id: reviews.length + 1,
        case_id: caseId,
        revision: reviews.filter((r) => r.case_id === caseId).length + 1,
        after_reveal: false,
        created_at: "2026-12-26T10:00:00.000000Z",
      };
      reviews.push(review);
      return reply(review, 201);
    }
    return failure(404, "not_found", "no such operation");
  }

  const fetchMock = vi.fn(async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, "http://127.0.0.1");
    const call: Call = {
      method: init.method ?? "GET",
      path: url.pathname,
      params: url.searchParams,
      headers: (init.headers ?? {}) as Record<string, string>,
      body: typeof init.body === "string" ? JSON.parse(init.body) : undefined,
    };
    calls.push(call);
    for (const override of overrides) {
      const response = override(call);
      if (response) return response;
    }
    return answer(call);
  });
  vi.stubGlobal("fetch", fetchMock);

  return {
    calls,
    reviews,
    override: (handler: Override) => overrides.unshift(handler),
    restore: () => overrides.splice(0),
    saves: () => calls.filter((c) => c.method === "POST" && c.path.endsWith("/reviews")),
  };
}
