import { GLYPH_NAMES, GLYPHS, type GlyphName } from "@stratum/shared/glyphs";

export { GLYPH_NAMES, type GlyphName };

/** Two-tone architectural glyph: tinted back plate behind a 1.6-unit front line. */
export function Glyph({ name, size = 22 }: { name: GlyphName; size?: number }) {
  const spec = GLYPHS[name];

  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      {spec.plate ? (
        <path d={spec.plate} fill="var(--glyph-plate, currentColor)" fillOpacity={0.16} />
      ) : null}
      {spec.front.map((d) => (
        <path
          key={d}
          d={d}
          stroke="currentColor"
          strokeWidth={1.6}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ))}
    </svg>
  );
}
