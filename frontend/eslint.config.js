import hooks from "eslint-plugin-react-hooks";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig(
  { ignores: ["dist"] },
  tseslint.configs.recommended,
  hooks.configs.flat.recommended,
  {
    linterOptions: { reportUnusedDisableDirectives: "error" },
    rules: {
      "react-hooks/exhaustive-deps": "error",
      // These two prepare code for the React Compiler, which this project does not use. The first
      // refuses a ref that keeps the last answer on screen while the next one loads, the second
      // refuses `window.location.hash = …`, which is how this page navigates.
      "react-hooks/refs": "off",
      "react-hooks/immutability": "off",
    },
  },
);
