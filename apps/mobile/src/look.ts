/** The same glass strata as on the web: canvas, ink, cobalt accent. A test holds these against
 * the web's style sheet, which stays the one place to change them. */
import { useColorScheme } from "react-native";

export const LIGHT = {
  canvas: "#e9f1f8",
  glowCobalt: "#bddbfb",
  glowSea: "#bceceb",
  glowAmber: "#fae4c7",
  paneSolid: "#f6fafd",
  raised: "#ffffff",
  well: "#eff6fb",
  ink: "#161f30",
  ink2: "#3d485b",
  ink3: "#515c6c",
  line: "#161f3017",
  lineStrong: "#161f302b",
  lineControl: "#6c7989",
  accent: "#1853c6",
  accentLit: "#1a6fe1",
  accentWash: "#1853c61a",
  onAccent: "#fcfeff",
  danger: "#b01e25",
  dangerWash: "#b01e2517",
  done: "#006344",
  warn: "#804d0c",
  edge: "#fffffff2",
  shade: "#2f477321",
};
export type Colors = typeof LIGHT;
export const DARK: Colors = {
  canvas: "#0a0f19",
  glowCobalt: "#173268",
  glowSea: "#00393c",
  glowAmber: "#3c2111",
  paneSolid: "#151b25",
  raised: "#222936",
  well: "#060a13",
  ink: "#eef2f7",
  ink2: "#bdc5d0",
  ink3: "#a2acb9",
  line: "#eef2f717",
  lineStrong: "#eef2f72b",
  lineControl: "#758193",
  accent: "#84b7f9",
  accentLit: "#9bccff",
  accentWash: "#84b7f929",
  onAccent: "#060f21",
  danger: "#fc9d95",
  dangerWash: "#fc9d9524",
  done: "#69d6aa",
  warn: "#f0be67",
  edge: "#ffffff24",
  shade: "#00000280",
};

/** The four layers of a project: fills only, never text. */
export const LAYERS = {
  plan: "#3f78ea",
  time: "#b3cfee",
  budget: "#5cc9c4",
  approval: "#f3b35e",
} as const;

export const useColors = (): Colors => (useColorScheme() === "dark" ? DARK : LIGHT);

export const TEXT = "Atkinson";
export const STRONG = "Atkinson-SemiBold";
export const CODE = "AtkinsonMono";

/** A phone is read at arm's length, so one step larger than on the web. The same ratio, 1.25. */
export const SIZE = { note: 13, body: 16, lead: 20, title: 25 } as const;
export const SPACE = { hair: 4, small: 8, base: 12, wide: 16, section: 28 } as const;
export const RADIUS = { small: 6, control: 10, card: 12, panel: 18 } as const;
/** The smallest thing a thumb can be asked to hit. */
export const TOUCH = 44;

export const EDGE = {
  pane: (colors: Colors) =>
    `inset 0 1px 0 ${colors.edge}, 0 0 0 1px ${colors.line}, 0 1px 2px ${colors.shade}, 0 12px 32px -16px ${colors.shade}`,
  raised: (colors: Colors) =>
    `inset 0 1px 0 ${colors.edge}, 0 0 0 1px ${colors.line}, 0 1px 2px ${colors.shade}, 0 4px 10px -6px ${colors.shade}`,
} as const;
