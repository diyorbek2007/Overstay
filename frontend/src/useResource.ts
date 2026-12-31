import { useCallback, useEffect, useRef, useState } from "react";

interface State<T> {
  key: string;
  data?: T;
  error?: Error;
}

/**
 * Load something identified by `key`. A response for any other key is dropped,
 * so fast navigation can never show one case's records under another's heading.
 *
 * This asks as soon as a page shows it, so it is for reading. A calculation belongs in `runs.ts`.
 */
export function useResource<T>(key: string, load: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<State<T>>({ key });
  const [attempt, setAttempt] = useState(0);
  const loader = useRef(load);
  loader.current = load;

  useEffect(() => {
    const controller = new AbortController();
    loader.current(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ key, data });
      },
      (error: Error) => {
        // Keep what is already shown for this key; report the failed refresh beside it.
        if (!controller.signal.aborted)
          setState((old) => ({ key, data: old.key === key ? old.data : undefined, error }));
      },
    );
    return () => controller.abort();
  }, [key, attempt]);

  const reload = useCallback(() => {
    setState((old) => ({ key: old.key, data: old.data }));
    setAttempt((n) => n + 1);
  }, []);

  const current: State<T> = state.key === key ? state : { key };
  return {
    data: current.data,
    error: current.error,
    loading: current.data === undefined && current.error === undefined,
    reload,
  };
}
