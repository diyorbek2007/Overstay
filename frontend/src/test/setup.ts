import { cleanup, configure } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { clearAllDrafts } from "../drafts";

// How long to wait for the page to settle. The default of one second is too short on a busy computer.
configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
  clearAllDrafts();
  window.location.hash = "";
  vi.unstubAllGlobals();
});
