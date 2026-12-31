import type {
  CapacityOptions,
  CapacityTrace,
  CaseEvidence,
  Comparison,
  Evaluation,
  ExperimentData,
  ExperimentOptions,
  ItemTrace,
  QueueCase,
  Relationships,
  Review,
  ReviewRequest,
  Simulation,
} from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly where = "",
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const UNREACHABLE = "Cannot reach the local service. Check that it is still running, then retry.";
export const TIMEOUT_MS = 15_000;

async function send(path: string, init: RequestInit = {}, signal?: AbortSignal): Promise<Response> {
  const controller = new AbortController();
  const stop = () => controller.abort();
  signal?.addEventListener("abort", stop);
  const timer = setTimeout(stop, TIMEOUT_MS);
  let response: Response;
  try {
    response = await fetch(path, { ...init, signal: controller.signal });
  } catch {
    throw new ApiError(0, "unavailable", UNREACHABLE);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", stop);
  }
  if (response.ok) return response;
  let error: { code?: string; message?: string; where?: string } | undefined;
  try {
    error = (await response.json()).error;
  } catch {
    error = undefined;
  }
  if (!error?.message) throw new ApiError(response.status, "unavailable", UNREACHABLE);
  throw new ApiError(response.status, error.code ?? "error", error.message, error.where);
}

async function json<T>(path: string, init?: RequestInit, signal?: AbortSignal): Promise<T> {
  const response = await send(path, init, signal);
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError(response.status, "unavailable", UNREACHABLE);
  }
}

const writeHeaders = { "Content-Type": "application/json", "X-Overstay-Client": "1" };

function post(body: unknown): RequestInit {
  return {
    method: "POST",
    headers: writeHeaders,
    body: JSON.stringify(body),
  };
}

/** A calculation takes its inputs from the address and is asked for like a write. */
const CALCULATE = post({});

function query(params: Record<string, string | number | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

const experimentPath = (name: string) => `/api/experiments/${encodeURIComponent(name)}`;
const capacityPath = (name: string) => `/api/capacity/${encodeURIComponent(name)}`;
const casePath = (id: string) => `/api/cases/${encodeURIComponent(id)}`;

export const api = {
  importCase: (file: File, newVersion: boolean) =>
    json<{ case_id: string; status: string; version: number; sha256: string }>(
      "/api/cases" + query({ new_version: newVersion ? "true" : null }),
      { method: "POST", headers: writeHeaders, body: file },
    ),
  queue: (signal?: AbortSignal, asOf?: string | null) =>
    json<{ cases: QueueCase[]; unreadable: string[] }>("/api/cases" + query({ as_of: asOf }), undefined, signal),

  evidence: (id: string, asOf: string | null, signal?: AbortSignal) =>
    json<CaseEvidence>(casePath(id) + query({ as_of: asOf }), undefined, signal),

  reviews: (id: string, asOf: string, signal?: AbortSignal) =>
    json<{ reviews: Review[] }>(
      `${casePath(id)}/reviews${query({ as_of: asOf })}`, undefined, signal,
    ).then((r) => r.reviews),

  step: (id: string, direction: "start" | "previous" | "next", asOf: string) =>
    json<{ as_of: string | null }>(`${casePath(id)}/step${query({ direction, as_of: asOf })}`).then(
      (r) => r.as_of,
    ),

  saveReview: (id: string, review: ReviewRequest) =>
    json<Review>(`${casePath(id)}/reviews`, post(review)),

  evaluate: (id: string, asOf: string, version: number) =>
    json<Evaluation>(`${casePath(id)}/evaluations${query({ as_of: asOf, version })}`, post({})),

  relationships: (id: string, asOf: string | null, signal?: AbortSignal) =>
    json<Relationships>(`${casePath(id)}/relationships${query({ as_of: asOf })}`, undefined, signal),

  relationshipsReport: (id: string, asOf: string) =>
    send(`${casePath(id)}/relationships${query({ format: "markdown", as_of: asOf })}`).then((r) =>
      r.text(),
    ),

  experiments: (signal?: AbortSignal) =>
    json<ExperimentOptions>("/api/experiments", undefined, signal),

  experiment: (name: string, signal?: AbortSignal) =>
    json<ExperimentData>(experimentPath(name), CALCULATE, signal),

  comparison: (name: string, signal?: AbortSignal) =>
    json<Comparison>(`${experimentPath(name)}/comparison`, CALCULATE, signal),

  comparisonReport: (name: string) =>
    send(`${experimentPath(name)}/comparison?format=markdown`, CALCULATE).then((r) => r.text()),

  experimentItem: (name: string, item: string, signal?: AbortSignal) =>
    json<ItemTrace>(`${experimentPath(name)}/items/${encodeURIComponent(item)}`, CALCULATE, signal),

  capacityOptions: (signal?: AbortSignal) =>
    json<CapacityOptions>("/api/capacity", undefined, signal),

  capacity: (name: string, inputs: Record<string, string>, signal?: AbortSignal) =>
    json<Simulation>(capacityPath(name) + query(inputs), CALCULATE, signal),

  capacityReport: (name: string, inputs: Record<string, string>) =>
    send(capacityPath(name) + query({ ...inputs, format: "markdown" }), CALCULATE).then((r) =>
      r.text(),
    ),

  capacityItem: (name: string, item: string, inputs: Record<string, string>, signal?: AbortSignal) =>
    json<CapacityTrace>(
      `${capacityPath(name)}/items/${encodeURIComponent(item)}${query(inputs)}`, CALCULATE, signal,
    ),

  report: (id: string, asOf: string, version: number, format: "markdown" | "html" = "markdown") =>
    send(`${casePath(id)}/report${query({ format, as_of: asOf, version })}`).then((r) =>
      r.text(),
    ),
};
