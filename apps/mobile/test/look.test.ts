/** The web's style sheet is where the colors are decided. This holds the app to it. */
import { readFileSync } from "node:fs";
import { DARK, LAYERS, LIGHT } from "../src/look.ts";

const css = readFileSync(`${__dirname}/../../../packages/ui/src/styles.css`, "utf8");

function hex(oklch: string): string {
  const [l = 0, c = 0, h = 0, a = 1] = (oklch.match(/[\d.]+/g) ?? []).map(Number);
  const x = c * Math.cos((h * Math.PI) / 180);
  const y = c * Math.sin((h * Math.PI) / 180);
  const L = (l / 100 + 0.3963377774 * x + 0.2158037573 * y) ** 3;
  const M = (l / 100 - 0.1055613458 * x - 0.0638541728 * y) ** 3;
  const S = (l / 100 - 0.0894841775 * x - 1.291485548 * y) ** 3;
  const rgb = [
    4.0767416621 * L - 3.3077115913 * M + 0.2309699292 * S,
    -1.2684380046 * L + 2.6097574011 * M - 0.3413193965 * S,
    -0.0041960863 * L - 0.7034186147 * M + 1.707614701 * S,
  ].map((v) => {
    const at = Math.max(0, v);
    return Math.min(1, at <= 0.0031308 ? 12.92 * at : 1.055 * at ** (1 / 2.4) - 0.055);
  });
  return `#${[...rgb, ...(a < 1 ? [a] : [])]
    .map((v) =>
      Math.round(255 * v)
        .toString(16)
        .padStart(2, "0"),
    )
    .join("")}`;
}

test.each(Object.keys(LIGHT) as (keyof typeof LIGHT)[])("%s is the web's", (name) => {
  const token = name.replace(/([A-Z]|\d)/g, "-$1").toLowerCase();
  const found = new RegExp(
    `--${token}: light-dark\\((oklch\\([^)]*\\)), (oklch\\([^)]*\\))\\)`,
  ).exec(css);
  expect([LIGHT[name], DARK[name]]).toEqual([hex(found?.[1] ?? ""), hex(found?.[2] ?? "")]);
});

test.each(Object.keys(LAYERS) as (keyof typeof LAYERS)[])("layer %s is the web's", (name) => {
  const found = new RegExp(`--layer-${name}: (#[0-9a-f]{6});`).exec(css);
  expect(LAYERS[name]).toBe(found?.[1]);
});
