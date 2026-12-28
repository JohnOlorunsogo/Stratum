import { createElement, Fragment } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  Core,
  type CoreLayers,
  FILE_KINDS,
  FileTile,
  GLYPH_NAMES,
  Glyph,
  hasScene,
  Mark,
  SCENE_NAMES,
  Scene,
} from "./index.ts";
import { resolveSceneUrls } from "./scenes.tsx";

const SCENE_FILES = Object.keys(
  import.meta.glob<string>("./scenes/*", { eager: true, query: "?url", import: "default" }),
).map((entry) => entry.replace("./scenes/", ""));

function extractIds(html: string): string[] {
  return [...html.matchAll(/\bid="([^"]+)"/g)].map((match) => match[1] ?? "");
}

function extractFrontPaths(svg: string): string[] {
  // Front lines carry stroke="currentColor"; back plates carry fillOpacity without stroke.
  return [...svg.matchAll(/<path[^>]*d="([^"]+)"[^>]*stroke="currentColor"[^>]*>/g)].map(
    (match) => match[1] ?? "",
  );
}

function assertCoreInsideViewBox(layers?: CoreLayers) {
  const html = renderToStaticMarkup(createElement(Core, layers ? { layers } : {}));
  expect(html).toContain('viewBox="0 0 360 330"');
  expect(html).not.toContain("NaN");
  expect(html).not.toContain("Infinity");

  const pathMatches = [...html.matchAll(/<path[^>]*d="([^"]+)"[^>]*stroke-width="([0-9.]+)"/g)];
  expect(pathMatches.length).toBeGreaterThan(0);

  for (const match of pathMatches) {
    const d = match[1] ?? "";
    const pad = Number(match[2]) / 2;
    // Core paths use only absolute M, L, V, and Z commands.
    let x = 0;
    let y = 0;
    for (const token of d.matchAll(/([MLV])\s*([0-9.+-]+)(?:\s+([0-9.+-]+))?/g)) {
      const cmd = token[1];
      if (cmd === "V") {
        y = Number(token[2]);
      } else {
        x = Number(token[2]);
        y = Number(token[3]);
      }
      expect(x - pad, `x=${x} pad=${pad} in ${d}`).toBeGreaterThanOrEqual(0);
      expect(x + pad, `x=${x} pad=${pad} in ${d}`).toBeLessThanOrEqual(360);
      expect(y - pad, `y=${y} pad=${pad} in ${d}`).toBeGreaterThanOrEqual(0);
      expect(y + pad, `y=${y} pad=${pad} in ${d}`).toBeLessThanOrEqual(330);
    }
  }

  const ellipse = html.match(
    /<ellipse[^>]*cx="([0-9.]+)"[^>]*cy="([0-9.]+)"[^>]*rx="([0-9.]+)"[^>]*ry="([0-9.]+)"/,
  );
  expect(ellipse).not.toBeNull();
  if (ellipse) {
    const cx = Number(ellipse[1]);
    const cy = Number(ellipse[2]);
    const rx = Number(ellipse[3]);
    const ry = Number(ellipse[4]);
    expect(cx - rx).toBeGreaterThanOrEqual(0);
    expect(cx + rx).toBeLessThanOrEqual(360);
    expect(cy - ry).toBeGreaterThanOrEqual(0);
    expect(cy + ry).toBeLessThanOrEqual(330);
  }
}

describe("Glyph", () => {
  it("renders all 55 glyphs with unique front lines and clean SVG structure", () => {
    expect(GLYPH_NAMES).toHaveLength(55);
    const seen = new Map<string, string>();

    for (const name of GLYPH_NAMES) {
      const html = renderToStaticMarkup(createElement(Glyph, { name }));
      expect(html).toMatch(/^<svg /);
      expect(html).toContain('viewBox="0 0 24 24"');
      expect(html).toContain('aria-hidden="true"');
      expect(extractIds(html)).toEqual([]);
      expect(html).not.toContain("Gradient");
      expect(html).not.toContain("<filter");

      const front = extractFrontPaths(html);
      expect(front.length, `${name} front path count`).toBeGreaterThanOrEqual(1);
      expect(front.length, `${name} front path count`).toBeLessThanOrEqual(4);

      for (const pathMatch of html.matchAll(/<path[^>]*d="([^"]+)"/g)) {
        const d = pathMatch[1] ?? "";
        const excessive = [...d.matchAll(/\d*\.\d{3,}/g)].map((m) => m[0]);
        expect(excessive, `${name} coordinates exceed 2 decimals`).toEqual([]);
      }

      const signature = front.join("|");
      expect(seen.has(signature), `${name} duplicates ${seen.get(signature)}`).toBe(false);
      seen.set(signature, name);
    }
  });
});

describe("FileTile", () => {
  it("renders all 10 file kinds and avoids id collisions across instances", () => {
    expect(FILE_KINDS).toHaveLength(10);

    for (const kind of FILE_KINDS) {
      const html = renderToStaticMarkup(createElement(FileTile, { kind }));
      expect(html).toContain('viewBox="0 0 40 48"');
      expect(html).toContain('aria-hidden="true"');
    }

    const pair = renderToStaticMarkup(
      createElement(
        Fragment,
        null,
        createElement(FileTile, { kind: "pdf" }),
        createElement(FileTile, { kind: "pdf" }),
      ),
    );
    const ids = extractIds(pair);
    expect(ids.length).toBeGreaterThan(0);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe("Mark and Core", () => {
  it("renders Mark with its three rhombuses", () => {
    const html = renderToStaticMarkup(createElement(Mark));
    expect(html).toContain('viewBox="0 0 26 26"');
    expect(html).toContain('aria-hidden="true"');
    expect([...html.matchAll(/<path /g)]).toHaveLength(3);
  });

  it("keeps Core inside its viewBox for layers at 0 and 1", () => {
    assertCoreInsideViewBox();
    assertCoreInsideViewBox({});
    assertCoreInsideViewBox({ plan: 0, time: 0, budget: 0, approval: 0 });
    assertCoreInsideViewBox({ plan: 1, time: 1, budget: 1, approval: 1 });
    assertCoreInsideViewBox({ plan: 0, time: 1, budget: 0, approval: 1 });
    assertCoreInsideViewBox({ plan: 1, time: 0, budget: 1, approval: 0 });
    assertCoreInsideViewBox({
      plan: Number.NaN,
      time: -1,
      budget: 2,
      approval: Number.POSITIVE_INFINITY,
    });
  });

  it("draws missing budget or approval slabs as ghosts when layers is given", () => {
    const plain = renderToStaticMarkup(createElement(Core));
    expect(plain).not.toContain('data-ghost="true"');

    const partial = renderToStaticMarkup(createElement(Core, { layers: { plan: 0.5 } }));
    expect([...partial.matchAll(/data-ghost="true"/g)]).toHaveLength(2);
    expect(partial).toContain('fill-opacity="0.18"');
    expect(partial).toContain('stroke="var(--line-control)"');
    expect(partial).toContain('stroke-opacity="0.6"');
    assertCoreInsideViewBox({ plan: 0.5 });

    const withBudget = renderToStaticMarkup(
      createElement(Core, { layers: { plan: 0.5, budget: 0.4 } }),
    );
    expect([...withBudget.matchAll(/data-ghost="true"/g)]).toHaveLength(1);
    assertCoreInsideViewBox({ plan: 0.5, budget: 0.4 });

    const full = renderToStaticMarkup(
      createElement(Core, { layers: { plan: 0.5, budget: 0.4, approval: 1 } }),
    );
    expect(full).not.toContain('data-ghost="true"');
  });

  it("omits the blurred shadow below 64px", () => {
    const small = renderToStaticMarkup(createElement(Core, { size: 63 }));
    expect(small).not.toContain("<ellipse");
    expect(small).not.toContain("blur(");

    const rail = renderToStaticMarkup(createElement(Core, { size: 24 }));
    expect(rail).not.toContain("<ellipse");

    const large = renderToStaticMarkup(createElement(Core, { size: 64 }));
    expect(large).toContain("<ellipse");
  });

  it("shares no id between two Core instances on one page", () => {
    const html = renderToStaticMarkup(
      createElement(Fragment, null, createElement(Core), createElement(Core)),
    );
    const ids = extractIds(html);
    expect(ids.length).toBeGreaterThan(0);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe("Scene", () => {
  it("renders both theme images with spot or stage dimensions and returns null for unknown names", () => {
    const spot = renderToStaticMarkup(createElement(Scene, { name: "tasks-none" }));
    expect(spot).toContain('class="scene"');
    expect(spot).toContain('aria-hidden="true"');
    expect(spot).toContain('class="of-light"');
    expect(spot).toContain('class="of-dark"');
    expect(spot).toContain('alt=""');
    expect(spot).toContain('width="800"');
    expect(spot).toContain('height="600"');
    expect(spot).toContain('loading="lazy"');
    expect(spot).toContain('decoding="async"');
    expect(spot).toContain('draggable="false"');

    const stage = renderToStaticMarkup(createElement(Scene, { name: "door-core" }));
    expect(stage).toContain('class="scene"');
    expect(stage).toContain('width="864"');
    expect(stage).toContain('height="1080"');

    expect(resolveSceneUrls("tasks-none")).not.toBeNull();
    expect(resolveSceneUrls("not-a-real-scene-name")).toBeNull();
    expect(hasScene("door-core")).toBe(true);
    for (const name of SCENE_NAMES) {
      expect(hasScene(name)).toBe(resolveSceneUrls(name) !== null);
    }
  });

  it("matches every file in scenes/ to a SceneName and its partner in the other theme", () => {
    const known = new Set<string>(SCENE_NAMES);
    const fileSet = new Set(SCENE_FILES);

    for (const file of SCENE_FILES) {
      const match = file.match(/^([a-z0-9-]+)-(light|dark)\.webp$/);
      expect(match, `unexpected scene file ${file}`).not.toBeNull();
      if (!match) {
        continue;
      }
      const name = match[1] ?? "";
      const theme = match[2] ?? "";
      expect(known.has(name), `${file} is not a SceneName`).toBe(true);
      const partner = `${name}-${theme === "light" ? "dark" : "light"}.webp`;
      expect(fileSet.has(partner), `${file} is missing its partner ${partner}`).toBe(true);
    }
  });
});
