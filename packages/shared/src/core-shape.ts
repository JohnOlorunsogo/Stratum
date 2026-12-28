/** Four-slab glass core geometry and materials shared by web and phone. */

export interface CoreLayers {
  plan?: number;
  time?: number;
  budget?: number;
  approval?: number;
}

export type Material = readonly [light: string, body: string, deep: string];

export const MATERIALS: Record<"cobalt" | "ice" | "sea" | "amber", Material> = {
  cobalt: ["#8fbcff", "#3f78ea", "#1c4fc0"],
  ice: ["#ffffff", "#dcecfb", "#b3cfee"],
  sea: ["#c3f3ee", "#5cc9c4", "#2c9ea3"],
  amber: ["#ffe0ac", "#f3b35e", "#d98a35"],
};

export const CORE_WIDTH = 360;
export const CORE_HEIGHT = 330;
export const SLAB_WIDTH = 250;
export const SLAB_HALF_H = SLAB_WIDTH / 4;
export const SLAB_CX = 180;
const MIN_THICKNESS = 8;
const MAX_THICKNESS = 30;
const LAYER_GAP = 22;

export interface SlabLayout {
  key: "plan" | "time" | "budget" | "approval";
  cy: number;
  t: number;
  colors: Material;
  opacity: number;
  ghost: boolean;
}

const DEFAULT_SLABS = [
  { key: "plan", cy: 214, t: 26, colors: MATERIALS.cobalt, opacity: 1, ghost: false },
  { key: "time", cy: 170, t: 14, colors: MATERIALS.ice, opacity: 0.82, ghost: false },
  { key: "budget", cy: 128, t: 22, colors: MATERIALS.sea, opacity: 0.86, ghost: false },
  { key: "approval", cy: 82, t: 12, colors: MATERIALS.amber, opacity: 0.9, ghost: false },
] as const satisfies readonly SlabLayout[];

function clampUnit(value: number): number {
  return Math.min(1, Math.max(0, value));
}

function thicknessFor(value: number | undefined, fallback: number): number {
  if (value === undefined || !Number.isFinite(value)) {
    return fallback;
  }
  return MIN_THICKNESS + clampUnit(value) * (MAX_THICKNESS - MIN_THICKNESS);
}

function hasAnyLayer(layers: CoreLayers | undefined): layers is CoreLayers {
  return (
    layers !== undefined &&
    (layers.plan !== undefined ||
      layers.time !== undefined ||
      layers.budget !== undefined ||
      layers.approval !== undefined)
  );
}

export function layoutSlabs(layers: CoreLayers | undefined): {
  slabs: SlabLayout[];
  shadowCy: number;
  shadowRy: number;
} {
  if (!hasAnyLayer(layers)) {
    return {
      slabs: DEFAULT_SLABS.map((slab) => ({ ...slab })),
      shadowCy: 272,
      shadowRy: 42,
    };
  }

  const tPlan = thicknessFor(layers.plan, DEFAULT_SLABS[0].t);
  const tTime = thicknessFor(layers.time, DEFAULT_SLABS[1].t);
  const tBudget = thicknessFor(layers.budget, DEFAULT_SLABS[2].t);
  const tApproval = thicknessFor(layers.approval, DEFAULT_SLABS[3].t);
  const ghostBudget = layers.budget === undefined;
  const ghostApproval = layers.approval === undefined;

  // Center the four-slab stack inside the 330-unit viewBox with equal vertical gaps.
  const totalSpan = 2 * SLAB_HALF_H + tPlan + tTime + tBudget + tApproval + 3 * LAYER_GAP;
  const topY = (CORE_HEIGHT - totalSpan) / 2;

  const cyApproval = topY + SLAB_HALF_H;
  const cyBudget = cyApproval + tApproval + LAYER_GAP;
  const cyTime = cyBudget + tBudget + LAYER_GAP;
  const cyPlan = cyTime + tTime + LAYER_GAP;

  const cobaltBottom = cyPlan + SLAB_HALF_H + tPlan;
  const shadowRy = 36;
  const shadowCy = Math.min(CORE_HEIGHT - shadowRy - 8, cobaltBottom - 26);

  return {
    slabs: [
      { key: "plan", cy: cyPlan, t: tPlan, colors: MATERIALS.cobalt, opacity: 1, ghost: false },
      { key: "time", cy: cyTime, t: tTime, colors: MATERIALS.ice, opacity: 0.82, ghost: false },
      {
        key: "budget",
        cy: cyBudget,
        t: tBudget,
        colors: ghostBudget ? MATERIALS.ice : MATERIALS.sea,
        opacity: 0.86,
        ghost: ghostBudget,
      },
      {
        key: "approval",
        cy: cyApproval,
        t: tApproval,
        colors: ghostApproval ? MATERIALS.ice : MATERIALS.amber,
        opacity: 0.9,
        ghost: ghostApproval,
      },
    ],
    shadowCy,
    shadowRy,
  };
}

/** The stack pulled apart, so that something can be said beside each layer. The top one first. */
export function layoutApart(layers: CoreLayers): {
  slabs: SlabLayout[];
  height: number;
  /** Where each layer is, as a share of the height. */
  at: number[];
} {
  const order = ["approval", "budget", "time", "plan"] as const;
  let cy = SLAB_HALF_H + 12;
  const slabs = order.map((key): SlabLayout => {
    const usual = DEFAULT_SLABS.find((s) => s.key === key) as SlabLayout;
    const ghost = layers[key] === undefined;
    const t = thicknessFor(layers[key] ?? 0.3, usual.t);
    const slab = { ...usual, cy, t, ghost, colors: ghost ? MATERIALS.ice : usual.colors };
    cy += t + SLAB_HALF_H;
    return slab;
  });
  const last = slabs.at(-1) as SlabLayout;
  const height = last.cy + last.t + SLAB_HALF_H + 18;
  return { slabs, height, at: slabs.map((s) => (s.cy + s.t / 2) / height) };
}

export function slabPaths(cy: number, t: number) {
  const halfW = SLAB_WIDTH / 2;
  const leftX = SLAB_CX - halfW;
  const rightX = SLAB_CX + halfW;
  const topY = cy - SLAB_HALF_H;
  const bottomY = cy + SLAB_HALF_H;
  return {
    topFace: `M${SLAB_CX} ${topY}L${rightX} ${cy}L${SLAB_CX} ${bottomY}L${leftX} ${cy}Z`,
    leftFace: `M${leftX} ${cy}L${SLAB_CX} ${bottomY}V${bottomY + t}L${leftX} ${cy + t}Z`,
    rightFace: `M${rightX} ${cy}L${SLAB_CX} ${bottomY}V${bottomY + t}L${rightX} ${cy + t}Z`,
    frontEdge: `M${leftX + 4} ${cy + 3}L${SLAB_CX} ${bottomY + 3}L${rightX - 4} ${cy + 3}`,
  };
}

/** Three-rhombus brand mark paths in a 26x26 viewBox. */
export const MARK_PATHS = [
  { d: "M13 12.4 24 18l-11 5.6L2 18z", fill: "#1c4fc0", opacity: 1 },
  { d: "M13 7.4 24 13l-11 5.6L2 13z", fill: "#5cc9c4", opacity: 0.88 },
  { d: "M13 2.4 24 8l-11 5.6L2 8z", fill: "#ffd595", opacity: 0.92 },
] as const;
