import { describe, expect, it } from "vitest";
import css from "./styles.css?raw";

function palette(block: string): Record<string, string> {
  return Object.fromEntries(
    [...block.matchAll(/--([a-z-]+):\s*(#[0-9a-f]{6})/g)].map((m) => [m[1]!, m[2]!]),
  );
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

function ratio(a: string, b: string): number {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high! + 0.05) / (low! + 0.05);
}

const [light, dark] = css.split("@media screen {");
const TEXT = ["text", "muted", "accent", "close", "watch", "verify", "escalate", "warn"];

describe.each([
  ["light", palette(light!)],
  ["dark", palette(dark!.split("* {")[0]!)],
])("%s palette meets WCAG AA", (_name, colors) => {
  it.each(TEXT)("text colour %s", (name) => {
    for (const background of ["bg", "surface"])
      expect(ratio(colors[name]!, colors[background]!)).toBeGreaterThanOrEqual(4.5);
  });

  it("primary button text", () => {
    expect(ratio(colors["accent-text"]!, colors.accent!)).toBeGreaterThanOrEqual(4.5);
  });

  it("control borders and focus ring", () => {
    for (const name of ["control-border", "focus"])
      for (const background of ["bg", "surface"])
        expect(ratio(colors[name]!, colors[background]!)).toBeGreaterThanOrEqual(3);
  });
});

it("gives paper the light palette, because printers leave dark backgrounds out", () => {
  expect(light).toContain("color-scheme: light");
  expect(light).not.toContain("color-scheme: dark");
});

it("keeps hidden text of a scrolling table from making the page longer", () => {
  expect(css).toMatch(/\.table-wrap \{[^}]*position: relative;/);
});
