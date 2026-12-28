import { type ReactNode, useId } from "react";

export const FILE_KINDS = [
  "image",
  "video",
  "audio",
  "pdf",
  "document",
  "sheet",
  "slides",
  "design",
  "archive",
  "other",
] as const;

export type FileKind = (typeof FILE_KINDS)[number];

type Material = readonly [light: string, body: string, deep: string];

const TILE_MATERIALS: Record<"cobalt" | "ice" | "sea" | "amber" | "red", Material> = {
  cobalt: ["#8fbcff", "#3f78ea", "#1c4fc0"],
  ice: ["#ffffff", "#dcecfb", "#b3cfee"],
  sea: ["#c3f3ee", "#5cc9c4", "#2c9ea3"],
  amber: ["#ffe0ac", "#f3b35e", "#d98a35"],
  red: ["#ffc9c2", "#e5685c", "#b4362e"],
};

interface TileSpec {
  material: Material;
  symbolColor: string;
  flapColor: string;
  flapOpacity: number;
  symbol: ReactNode;
}

const ICE_INK = "#51607A";

const TILES: Record<FileKind, TileSpec> = {
  image: {
    material: TILE_MATERIALS.sea,
    symbolColor: "#ffffff",
    flapColor: "#ffffff",
    flapOpacity: 0.42,
    symbol: (
      <>
        <circle cx="17.5" cy="21.5" r="2" fill="currentColor" stroke="none" />
        <path d="M14.5 31.5l5.2-6 3.5 3.8 2.3-2.5 4 4.7z" />
      </>
    ),
  },
  video: {
    material: TILE_MATERIALS.cobalt,
    symbolColor: "#ffffff",
    flapColor: "#ffffff",
    flapOpacity: 0.42,
    symbol: <path d="M18.5 20.5 27.5 26l-9 5.5z" fill="currentColor" strokeLinejoin="round" />,
  },
  audio: {
    material: TILE_MATERIALS.amber,
    symbolColor: "#ffffff",
    flapColor: "#ffffff",
    flapOpacity: 0.45,
    symbol: <path d="M15 24.5v3M18.5 21.5v9M22 19.5v13M25.5 22.5v7M29 24.5v3" />,
  },
  pdf: {
    material: TILE_MATERIALS.red,
    symbolColor: "#ffffff",
    flapColor: "#ffffff",
    flapOpacity: 0.42,
    symbol: (
      <>
        <path d="M22 21.5c-2.2-1.2-5-1.2-7.5 0v10c2.5-1.2 5.3-1.2 7.5 0" />
        <path d="M22 21.5c2.2-1.2 5-1.2 7.5 0v10c-2.5-1.2-5.3-1.2-7.5 0V21.5" />
      </>
    ),
  },
  document: {
    material: TILE_MATERIALS.cobalt,
    symbolColor: "#ffffff",
    flapColor: "#ffffff",
    flapOpacity: 0.42,
    symbol: <path d="M15.5 22h13M15.5 26h13M15.5 30h8.5" />,
  },
  sheet: {
    material: TILE_MATERIALS.sea,
    symbolColor: "#ffffff",
    flapColor: "#ffffff",
    flapOpacity: 0.42,
    symbol: (
      <>
        <rect x="15" y="19.5" width="14" height="13" rx="1.5" />
        <path d="M19.7 19.5v13M24.3 19.5v13M15 23.8h14M15 28.2h14" />
      </>
    ),
  },
  slides: {
    material: TILE_MATERIALS.amber,
    symbolColor: "#ffffff",
    flapColor: "#ffffff",
    flapOpacity: 0.45,
    symbol: (
      <>
        <rect x="14.5" y="19.5" width="15" height="9.5" rx="1.5" />
        <path d="M22 29v3.5M18.5 32.5h7" />
      </>
    ),
  },
  design: {
    material: TILE_MATERIALS.sea,
    symbolColor: "#ffffff",
    flapColor: "#ffffff",
    flapOpacity: 0.42,
    symbol: (
      <>
        <path d="M22 18.5l5.5 8-3 5.5h-5l-3-5.5z" />
        <path d="M22 18.5v7" />
        <circle cx="22" cy="26.5" r="1.2" fill="currentColor" stroke="none" />
      </>
    ),
  },
  archive: {
    material: TILE_MATERIALS.ice,
    symbolColor: ICE_INK,
    flapColor: "#b3cfee",
    flapOpacity: 0.55,
    symbol: (
      <>
        <path d="M21 18.5h2M20 21.5h2M22 24.5h2M20 27.5h2" />
        <rect x="19.5" y="29.5" width="5" height="3.5" rx="1" />
      </>
    ),
  },
  other: {
    material: TILE_MATERIALS.ice,
    symbolColor: ICE_INK,
    flapColor: "#b3cfee",
    flapOpacity: 0.55,
    symbol: (
      <>
        <circle cx="22" cy="26" r="6" />
        <circle cx="22" cy="26" r="1.8" fill="currentColor" stroke="none" />
      </>
    ),
  },
};

// Upright 32x40 glass pane with 7-unit corner radius and a 9-unit folded top-right corner.
const FRONT_PANE = "M13 3H29L38 12V36A7 7 0 0 1 31 43H13A7 7 0 0 1 6 36V10A7 7 0 0 1 13 3Z";
const BACK_PANE = "M10 6H26L35 15V39A7 7 0 0 1 28 46H10A7 7 0 0 1 3 39V13A7 7 0 0 1 10 6Z";
const CORNER_FLAP = "M29 3V9A3 3 0 0 0 32 12H38Z";

/** Cast-glass file icon with a layered back pane and top-edge highlight. */
export function FileTile({ kind, size = 40 }: { kind: FileKind; size?: number }) {
  const uid = useId();
  const bodyId = `${uid}-body`;
  const backId = `${uid}-back`;
  const height = Math.round((size * 48) / 40);
  const spec = TILES[kind];
  const [light, body, deep] = spec.material;

  return (
    <svg width={size} height={height} viewBox="0 0 40 48" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id={backId} x1="3" y1="6" x2="35" y2="46" gradientUnits="userSpaceOnUse">
          <stop stopColor={body} />
          <stop offset="1" stopColor={deep} />
        </linearGradient>
        <linearGradient id={bodyId} x1="6" y1="3" x2="38" y2="43" gradientUnits="userSpaceOnUse">
          <stop stopColor={light} />
          <stop offset="0.52" stopColor={body} />
          <stop offset="1" stopColor={deep} />
        </linearGradient>
      </defs>
      <path d={BACK_PANE} fill={`url(#${backId})`} fillOpacity={0.36} />
      <path
        d={FRONT_PANE}
        fill={`url(#${bodyId})`}
        stroke={deep}
        strokeOpacity={0.22}
        strokeWidth={1}
      />
      <path d={CORNER_FLAP} fill={spec.flapColor} fillOpacity={spec.flapOpacity} />
      <path d="M13 3.5H28.5" stroke="#ffffff" strokeOpacity={0.7} strokeWidth={1} />
      <g
        color={spec.symbolColor}
        stroke="currentColor"
        strokeWidth={1.7}
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
      >
        {spec.symbol}
      </g>
    </svg>
  );
}
