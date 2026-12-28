import {
  CORE_HEIGHT,
  CORE_WIDTH,
  type CoreLayers,
  layoutApart,
  layoutSlabs,
  MARK_PATHS,
  type Material,
  SLAB_CX,
  SLAB_WIDTH,
  slabPaths,
} from "@stratum/shared/core-shape";
import { type CSSProperties, useId, useState } from "react";

export type { CoreLayers };

function claimSettle(place?: string): boolean {
  if (!place || typeof sessionStorage === "undefined") return false;
  const key = `stratum:core:${place}`;
  try {
    if (sessionStorage.getItem(key)) return false;
    sessionStorage.setItem(key, "1");
    return true;
  } catch {
    return false;
  }
}

function Slab({
  cy,
  t,
  colors,
  opacity,
  ghost,
  gradId,
  rimId,
  settleIndex,
}: {
  cy: number;
  t: number;
  colors: Material;
  opacity: number;
  ghost: boolean;
  gradId: string;
  rimId: string;
  settleIndex?: number | undefined;
}) {
  const [, body, deep] = colors;
  const { topFace, leftFace, rightFace, frontEdge } = slabPaths(cy, t);
  const className = settleIndex !== undefined ? "core-slab" : undefined;
  const style = settleIndex !== undefined ? ({ "--i": settleIndex } as CSSProperties) : undefined;

  if (ghost) {
    return (
      <g data-ghost="true" className={className} style={style} strokeLinejoin="round">
        <path
          d={leftFace}
          fill={body}
          fillOpacity={0.18}
          stroke="var(--line-control)"
          strokeOpacity={0.6}
          strokeWidth={1.6}
        />
        <path
          d={rightFace}
          fill={deep}
          fillOpacity={0.18}
          stroke="var(--line-control)"
          strokeOpacity={0.6}
          strokeWidth={1.6}
        />
        <path
          d={topFace}
          fill={`url(#${gradId})`}
          fillOpacity={0.18}
          stroke="var(--line-control)"
          strokeOpacity={0.6}
          strokeWidth={1.6}
        />
      </g>
    );
  }

  return (
    <g opacity={opacity} className={className} style={style} strokeLinejoin="round">
      <path d={leftFace} fill={body} stroke={body} strokeWidth={6} />
      <path d={rightFace} fill={deep} stroke={deep} strokeWidth={6} />
      <path d={topFace} fill={`url(#${gradId})`} stroke={`url(#${rimId})`} strokeWidth={3} />
      <path d={frontEdge} fill="none" stroke="#ffffff" strokeOpacity={0.55} strokeWidth={2} />
    </g>
  );
}

/** Three-stratum brand mark: cobalt under sea under amber. */
export function Mark({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 26 26" aria-hidden="true">
      {MARK_PATHS.map((p) => (
        <path
          key={p.d}
          d={p.d}
          fill={p.fill}
          fillOpacity={p.opacity === 1 ? undefined : p.opacity}
        />
      ))}
    </svg>
  );
}

/** Four isometric glass slabs representing plan, time, budget and approval. */
export function Core({
  size = 180,
  layers,
  settle,
}: {
  size?: number;
  layers?: CoreLayers;
  /** Session-once entrance key for Overview, sign-in, and My Work. */
  settle?: string;
}) {
  const uid = useId();
  const [animating] = useState(() => claimSettle(settle));
  const rimId = `${uid}-rim`;
  const height = Math.round((size * CORE_HEIGHT) / CORE_WIDTH);
  const { slabs, shadowCy, shadowRy } = layoutSlabs(layers);

  return (
    <svg
      width={size}
      height={height}
      viewBox={`0 0 ${CORE_WIDTH} ${CORE_HEIGHT}`}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={rimId} x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#ffffff" stopOpacity={0.95} />
          <stop offset="0.5" stopColor="#ffffff" stopOpacity={0.1} />
          <stop offset="1" stopColor="#ffffff" stopOpacity={0.55} />
        </linearGradient>
        {slabs.map((slab) => (
          <linearGradient key={slab.key} id={`${uid}-${slab.key}`} x1="0" y1="0" x2="1" y2="1">
            <stop stopColor={slab.colors[0]} />
            <stop offset="1" stopColor={slab.colors[1]} />
          </linearGradient>
        ))}
      </defs>
      {size >= 64 ? (
        <ellipse
          cx={SLAB_CX}
          cy={shadowCy}
          rx={150}
          ry={shadowRy}
          fill="#12234a"
          opacity={0.16}
          style={{ filter: "blur(14px)" }}
        />
      ) : null}
      {slabs.map((slab, index) => (
        <Slab
          key={slab.key}
          cy={slab.cy}
          t={slab.t}
          colors={slab.colors}
          opacity={slab.opacity}
          ghost={slab.ghost}
          gradId={`${uid}-${slab.key}`}
          rimId={rimId}
          settleIndex={animating ? index : undefined}
        />
      ))}
    </svg>
  );
}

/** The same four slabs pulled apart. Its place gives the height, and `layoutApart` says where each
 * layer is, for the words beside it. */
export function CoreApart({ layers }: { layers: CoreLayers }) {
  const uid = useId();
  const rimId = `${uid}-rim`;
  const { slabs, height } = layoutApart(layers);
  const margin = 9;
  return (
    <svg
      viewBox={`${SLAB_CX - SLAB_WIDTH / 2 - margin} 0 ${SLAB_WIDTH + 2 * margin} ${height}`}
      preserveAspectRatio="xMaxYMin meet"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={rimId} x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#ffffff" stopOpacity={0.95} />
          <stop offset="0.5" stopColor="#ffffff" stopOpacity={0.1} />
          <stop offset="1" stopColor="#ffffff" stopOpacity={0.55} />
        </linearGradient>
        {slabs.map((slab) => (
          <linearGradient key={slab.key} id={`${uid}-${slab.key}`} x1="0" y1="0" x2="1" y2="1">
            <stop stopColor={slab.colors[0]} />
            <stop offset="1" stopColor={slab.colors[1]} />
          </linearGradient>
        ))}
      </defs>
      <ellipse
        cx={SLAB_CX}
        cy={height - 40}
        rx={118}
        ry={26}
        fill="#12234a"
        opacity={0.16}
        style={{ filter: "blur(14px)" }}
      />
      {/* From the bottom up, so each lies over the one below it */}
      {slabs.toReversed().map((slab) => (
        <Slab
          key={slab.key}
          cy={slab.cy}
          t={slab.t}
          colors={slab.colors}
          opacity={slab.opacity}
          ghost={slab.ghost}
          gradId={`${uid}-${slab.key}`}
          rimId={rimId}
        />
      ))}
    </svg>
  );
}
