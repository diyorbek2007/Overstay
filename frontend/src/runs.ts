import { useSyncExternalStore } from "react";

/** One calculation. Without any of these fields nobody has asked for it yet. */
export interface Run<T> {
  running?: boolean;
  stopped?: boolean;
  error?: Error;
  data?: T;
}

const NOT_ASKED: Run<never> = {};

/**
 * The calculations of this page, by the inputs they belong to. An address only says which one is
 * meant. A page reads its state from here while it renders, and nothing but `start` makes the
 * service work, so following a link never does.
 *
 * Results stay until the page is closed or loaded again: going back to one asks for nothing.
 */
export class Runs {
  private readonly runs = new Map<string, Run<unknown>>();
  private readonly requests = new Map<string, AbortController>();
  private readonly listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  get<T>(key: string): Run<T> {
    return (this.runs.get(key) ?? NOT_ASKED) as Run<T>;
  }

  /** Does nothing while this calculation is running or when its result is here. */
  start<T>(key: string, calculate: (signal: AbortSignal) => Promise<T>) {
    const known = this.get<T>(key);
    if (known.running || known.data !== undefined) return;
    const request = new AbortController();
    this.requests.set(key, request);
    this.set(key, { running: true });
    const finish = (run: Run<T>) => {
      // An answer that arrives after `cancel` belongs to nobody.
      if (this.requests.get(key) !== request) return;
      this.requests.delete(key);
      this.set(key, run);
    };
    calculate(request.signal).then(
      (data) => finish({ data }),
      (error: Error) => finish({ error }),
    );
  }

  /** Stop waiting. The service finishes what it has begun, which takes less than a second. */
  cancel(key: string) {
    const request = this.requests.get(key);
    if (!request) return;
    this.requests.delete(key);
    this.set(key, { stopped: true });
    request.abort();
  }

  private set(key: string, run: Run<unknown>) {
    this.runs.set(key, run);
    this.listeners.forEach((listener) => listener());
  }
}

export const useRun = <T>(runs: Runs, key: string): Run<T> =>
  useSyncExternalStore(runs.subscribe, () => runs.get<T>(key));
