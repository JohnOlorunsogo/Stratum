import { describe, expect, it } from "vitest";
import css from "./styles.css?raw";

interface Rgba {
  r: number;
  g: number;
  b: number;
  a: number;
}

type Theme = "light" | "dark";

const THEMES: readonly Theme[] = ["light", "dark"];
const GLOWS = ["glow-cobalt", "glow-sea", "glow-amber"] as const;
const TEXT_TOKENS = ["ink", "ink-2", "ink-3", "accent", "danger", "done", "warn"] as const;
const ACCENT_WASH_TEXT = ["ink", "ink-2", "ink-3", "accent"] as const;
/** What carries a figure in a chart. */
const CHART_MARKS = ["chart-plan", "chart-time", "chart-money", "chart-client"] as const;
const DANGER_WASH_TEXT = ["ink", "ink-2", "ink-3", "danger"] as const;

function parseOklch(oklch: string): Rgba {
  const [l = 0, c = 0, h = 0, a = 1] = (oklch.match(/[\d.]+/g) ?? []).map(Number);
  const x = c * Math.cos((h * Math.PI) / 180);
  const y = c * Math.sin((h * Math.PI) / 180);
  const L = (l / 100 + 0.3963377774 * x + 0.2158037573 * y) ** 3;
  const M = (l / 100 - 0.1055613458 * x - 0.0638541728 * y) ** 3;
  const S = (l / 100 - 0.0894841775 * x - 1.291485548 * y) ** 3;
  const [r = 0, g = 0, b = 0] = [
    4.0767416621 * L - 3.3077115913 * M + 0.2309699292 * S,
    -1.2684380046 * L + 2.6097574011 * M - 0.3413193965 * S,
    -0.0041960863 * L - 0.7034186147 * M + 1.707614701 * S,
  ].map((v) => {
    const at = Math.max(0, v);
    return Math.min(1, at <= 0.0031308 ? 12.92 * at : 1.055 * at ** (1 / 2.4) - 0.055);
  });
  return { r, g, b, a };
}

function readTokens(): Record<Theme, Map<string, Rgba>> {
  const tokens: Record<Theme, Map<string, Rgba>> = { light: new Map(), dark: new Map() };
  const pattern = /--([a-z0-9-]+):\s*light-dark\((oklch\([^)]*\)),\s*(oklch\([^)]*\))\);/g;
  for (const match of css.matchAll(pattern)) {
    const name = match[1];
    const light = match[2];
    const dark = match[3];
    if (name && light && dark) {
      tokens.light.set(name, parseOklch(light));
      tokens.dark.set(name, parseOklch(dark));
    }
  }
  return tokens;
}

/** Alpha-composite foreground over background in sRGB, matching CSS painting. */
function over(fg: Rgba, bg: Rgba): Rgba {
  const a = fg.a + bg.a * (1 - fg.a);
  if (a === 0) return { r: 0, g: 0, b: 0, a: 0 };
  return {
    r: (fg.r * fg.a + bg.r * bg.a * (1 - fg.a)) / a,
    g: (fg.g * fg.a + bg.g * bg.a * (1 - fg.a)) / a,
    b: (fg.b * fg.a + bg.b * bg.a * (1 - fg.a)) / a,
    a,
  };
}

function linear(channel: number): number {
  return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
}

function luminance(color: Rgba): number {
  return 0.2126 * linear(color.r) + 0.7152 * linear(color.g) + 0.0722 * linear(color.b);
}

function contrast(fg: Rgba, bg: Rgba): number {
  const top = fg.a < 1 ? over(fg, bg) : fg;
  const l1 = luminance(top);
  const l2 = luminance(bg);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

const TOKENS = readTokens();

function token(theme: Theme, name: string): Rgba {
  const value = TOKENS[theme].get(name);
  if (!value) throw new Error(`Missing --${name} token in styles.css`);
  return value;
}

function surfacesFor(theme: Theme): [string, Rgba][] {
  const canvas = token(theme, "canvas");
  const pane = token(theme, "pane");
  const float = token(theme, "float");
  const ink = token(theme, "ink");
  return [
    ["canvas", canvas],
    ...GLOWS.map((glow): [string, Rgba] => [glow, token(theme, glow)]),
    ["pane over canvas", over(pane, canvas)],
    ...GLOWS.map((glow): [string, Rgba] => [`pane over ${glow}`, over(pane, token(theme, glow))]),
    ["pane-solid", token(theme, "pane-solid")],
    ["raised", token(theme, "raised")],
    ["well", token(theme, "well")],
    ["float over ink", over(float, ink)],
  ];
}

function washSurfacesFor(theme: Theme, washName: "accent-wash" | "danger-wash"): [string, Rgba][] {
  const wash = token(theme, washName);
  const pane = token(theme, "pane");
  const canvas = token(theme, "canvas");
  const bases: [string, Rgba][] = [
    ["pane-solid", token(theme, "pane-solid")],
    ["raised", token(theme, "raised")],
    ["well", token(theme, "well")],
    ["pane over canvas", over(pane, canvas)],
    ...GLOWS.map((glow): [string, Rgba] => [`pane over ${glow}`, over(pane, token(theme, glow))]),
  ];
  return bases.map(([label, base]) => [`${washName} over ${label}`, over(wash, base)]);
}

describe("token contrast", () => {
  for (const theme of THEMES) {
    it(`meets WCAG AA for text and controls in ${theme} theme`, () => {
      const surfaces = surfacesFor(theme);
      const failures: string[] = [];

      for (const [surfaceName, bg] of surfaces) {
        for (const textName of TEXT_TOKENS) {
          const ratio = contrast(token(theme, textName), bg);
          if (ratio < 4.5) {
            failures.push(`${theme}: ${textName} on ${surfaceName} = ${ratio.toFixed(2)} (< 4.5)`);
          }
        }
        const controlRatio = contrast(token(theme, "line-control"), bg);
        if (controlRatio < 3) {
          failures.push(
            `${theme}: line-control on ${surfaceName} = ${controlRatio.toFixed(2)} (< 3.0)`,
          );
        }
      }

      for (const [surfaceName, bg] of surfaces.filter(([name]) => name.startsWith("pane"))) {
        for (const mark of CHART_MARKS) {
          const ratio = contrast(token(theme, mark), bg);
          if (ratio < 3) {
            failures.push(`${theme}: ${mark} on ${surfaceName} = ${ratio.toFixed(2)} (< 3.0)`);
          }
        }
      }

      const onAccentRatio = contrast(token(theme, "on-accent"), token(theme, "accent"));
      if (onAccentRatio < 4.5) {
        failures.push(`${theme}: on-accent on accent = ${onAccentRatio.toFixed(2)} (< 4.5)`);
      }

      for (const [surfaceName, bg] of washSurfacesFor(theme, "accent-wash")) {
        for (const textName of ACCENT_WASH_TEXT) {
          const ratio = contrast(token(theme, textName), bg);
          if (ratio < 4.5) {
            failures.push(`${theme}: ${textName} on ${surfaceName} = ${ratio.toFixed(2)} (< 4.5)`);
          }
        }
      }

      for (const [surfaceName, bg] of washSurfacesFor(theme, "danger-wash")) {
        for (const textName of DANGER_WASH_TEXT) {
          const ratio = contrast(token(theme, textName), bg);
          if (ratio < 4.5) {
            failures.push(`${theme}: ${textName} on ${surfaceName} = ${ratio.toFixed(2)} (< 4.5)`);
          }
        }
      }

      expect(failures).toEqual([]);
    });
  }
});
