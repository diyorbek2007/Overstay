import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { clearAllDrafts } from "../drafts";

afterEach(() => {
  cleanup();
  clearAllDrafts();
  window.location.hash = "";
  vi.unstubAllGlobals();
});
