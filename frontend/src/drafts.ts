import { useCallback, useState } from "react";
import type { Action } from "./types";

export interface Draft {
  action: Action | "";
  rationale: string;
  nextAction: string;
  cited: string[];
  /** Identifier and content of the last submission, so a retry cannot save twice. */
  requestId: string;
  attempted: string;
}

export const EMPTY_DRAFT: Draft = {
  action: "",
  rationale: "",
  nextAction: "",
  cited: [],
  requestId: "",
  attempted: "",
};

const PREFIX = "overstay.draft.";
// Used when the browser refuses session storage.
const memory = new Map<string, Draft>();

/** One draft per case and cutoff: a note written at one moment never appears at another. */
export const draftKey = (caseId: string, asOf: string) => `${PREFIX}${caseId}@${asOf}`;

export function readDraft(key: string): Draft {
  try {
    const stored = window.sessionStorage.getItem(key);
    if (stored) return { ...EMPTY_DRAFT, ...(JSON.parse(stored) as Partial<Draft>) };
  } catch {
    // Fall through to the in-memory copy.
  }
  return memory.get(key) ?? EMPTY_DRAFT;
}

export const isBlank = (draft: Draft) =>
  !draft.action && !draft.rationale && !draft.nextAction && draft.cited.length === 0;

export function writeDraft(key: string, draft: Draft): void {
  const blank = isBlank(draft);
  if (blank) memory.delete(key);
  else memory.set(key, draft);
  try {
    if (blank) window.sessionStorage.removeItem(key);
    else window.sessionStorage.setItem(key, JSON.stringify(draft));
  } catch {
    // The in-memory copy still survives navigation inside the page.
  }
}

export function clearAllDrafts(): void {
  memory.clear();
  window.sessionStorage.clear();
}

export function useDraft(key: string) {
  const [state, setState] = useState(() => ({ key, draft: readDraft(key) }));
  const draft = state.key === key ? state.draft : readDraft(key);
  const update = useCallback(
    (change: (draft: Draft) => Draft) => {
      const next = change(readDraft(key));
      writeDraft(key, next);
      setState({ key, draft: next });
    },
    [key],
  );
  return [draft, update] as const;
}
