/** Which parts of a text someone searched for. As the server finds them: words by how they begin,
 * without case and accents. */

export interface Part {
  /** Where it begins in the text. */
  at: number;
  text: string;
  found: boolean;
}

const LETTER = /[\p{L}\p{N}]/u;
const fold = (s: string) => s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
const words = (s: string) => fold(s).match(/[\p{L}\p{N}]+/gu) ?? [];

/** Enough to search for. One letter begins a word in nearly every text. */
export const isEnough = (typed: string) => words(typed).join("").length >= 2;

export function marked(text: string, typed: string): Part[] {
  const sought = words(typed);
  const parts: Part[] = [];
  const add = (at: number, said: string, found: boolean) => {
    const last = parts.at(-1);
    if (last && last.found === found) last.text += said;
    else parts.push({ at, text: said, found });
  };
  let at = 0;
  // Words, and what lies between them
  for (const [piece] of text.matchAll(/[\p{L}\p{N}\p{M}]+|[^\p{L}\p{N}\p{M}]+/gu)) {
    const found = LETTER.test(piece) && sought.some((w) => fold(piece).startsWith(w));
    add(at, piece, found);
    at += piece.length;
  }
  return parts;
}
