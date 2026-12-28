import { GLYPH_NAMES, GLYPHS, type GlyphName } from "@stratum/shared/glyphs";

export { GLYPH_NAMES, type GlyphName };

/** An icon in 1.6-unit lines, in the color of the words beside it. */
export function Glyph({ name, size = 22 }: { name: GlyphName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      {GLYPHS[name].map((d) => (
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
