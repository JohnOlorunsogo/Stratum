/** What a page of the documentation is made of. Plain data, so it can be searched and tested. */
import type { GlyphName } from "@stratum/ui/art";

/** Text may hold **strong words**, `code`, and [links](page#section), to a page here, to a place in
 * Stratum such as /api, or to an address elsewhere. */
export type Block =
  | string
  /** In this order. */
  | { steps: string[] }
  | { list: string[] }
  /** Words and what they mean. */
  | { terms: [term: string, meaning: string][] }
  | { table: { head: string[]; rows: string[][] } }
  /** Good to know. */
  | { note: string }
  /** What cannot be undone, or is easy to get wrong. */
  | { careful: string }
  | { code: string };

export interface DocSection {
  /** Its place in the address. Kept as it is once people link to it. */
  id: string;
  title: string;
  /** Who may do this, when not everyone may. */
  who?: string;
  body: Block[];
}

export interface DocPage {
  /** Its place in the address, after /docs/. */
  slug: string;
  title: string;
  glyph: GlyphName;
  /** One sentence, shown under the title and in the list of pages. */
  about: string;
  sections: DocSection[];
}

export type Piece =
  { kind: "text" | "strong" | "code"; text: string } | { kind: "link"; text: string; to: string };

const MARKS = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)/g;

/** Takes the marks out of a text. */
export function pieces(text: string): Piece[] {
  const found: Piece[] = [];
  let at = 0;
  for (const m of text.matchAll(MARKS)) {
    if (m.index > at) found.push({ kind: "text", text: text.slice(at, m.index) });
    const [all, strong, code, words, to] = m;
    if (strong !== undefined) found.push({ kind: "strong", text: strong });
    else if (code !== undefined) found.push({ kind: "code", text: code });
    else found.push({ kind: "link", text: words as string, to: to as string });
    at = m.index + all.length;
  }
  if (at < text.length) found.push({ kind: "text", text: text.slice(at) });
  return found;
}

/** Every text of a block, with its marks. */
export function textsOf(block: Block): string[] {
  if (typeof block === "string") return [block];
  if ("steps" in block) return block.steps;
  if ("list" in block) return block.list;
  if ("terms" in block) return block.terms.flat();
  if ("table" in block) return [...block.table.head, ...block.table.rows.flat()];
  if ("note" in block) return [block.note];
  if ("careful" in block) return [block.careful];
  // Not marked up: what looks like a mark in code is code
  return [];
}

const plain = (text: string) =>
  pieces(text)
    .map((p) => p.text)
    .join("");

export interface Found {
  page: DocPage;
  section: DocSection;
  /** The words around what was typed, or how the section begins. */
  says: string;
}

const AROUND = 60;

/** The sections that hold every word typed. Those named after it come first. */
export function find(pages: DocPage[], typed: string): Found[] {
  const wanted = typed.toLowerCase().split(/\s+/).filter(Boolean);
  if (wanted.length === 0) return [];
  const found: (Found & { rank: number })[] = [];
  for (const page of pages) {
    for (const section of page.sections) {
      const body = section.body.flatMap((b) =>
        typeof b === "object" && "code" in b ? [b.code] : textsOf(b).map(plain),
      );
      const says = body.join(" ");
      const title = `${page.title} ${section.title}`.toLowerCase();
      const all = `${title} ${says.toLowerCase()}`;
      if (!wanted.every((w) => all.includes(w))) continue;
      const rank = wanted.every((w) => section.title.toLowerCase().includes(w))
        ? 0
        : wanted.every((w) => title.includes(w))
          ? 1
          : 2;
      const at = says.toLowerCase().indexOf(wanted[0] as string);
      // From the start of a word
      const from = at <= AROUND ? 0 : says.indexOf(" ", at - AROUND) + 1;
      const until = from + AROUND * 2.5;
      const cut = until < says.length ? `${says.slice(from, until).replace(/\s\S*$/, "")} …` : "";
      found.push({
        page,
        section,
        rank,
        says: `${from > 0 ? "… " : ""}${cut || says.slice(from)}`,
      });
    }
  }
  return found.sort((a, b) => a.rank - b.rank).map(({ rank: _, ...f }) => f);
}
