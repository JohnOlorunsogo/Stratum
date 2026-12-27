/** Shows rich text. It is a tree of known parts, never HTML, and anything unknown is left out. */
import { createElement, Fragment, type ReactNode } from "react";

interface Part {
  type?: string;
  text?: string;
  attrs?: Record<string, unknown>;
  marks?: { type: string; attrs?: Record<string, unknown> }[];
  content?: Part[];
}
export type RichTextDoc = Record<string, unknown>;

/** Someone or a team named in a text. The text keeps the id only, so the name is always today's. */
export interface Named {
  kind: "user" | "team";
  id: string;
  name: string;
}

const nameIn = (named: Named[], attrs: Part["attrs"]) =>
  named.find((n) => n.id === attrs?.id && n.kind === attrs?.kind)?.name ?? "someone";

/** With the names put back, for the editor. */
export function withNames(part: Part, named: Named[]): Part {
  if (part.type === "mention")
    return { ...part, attrs: { ...part.attrs, name: nameIn(named, part.attrs) } };
  return part.content ? { ...part, content: part.content.map((p) => withNames(p, named)) } : part;
}

/** Whether there is anything in it to read. */
export const saysAnything = (part: Part): boolean =>
  part.type === "mention" || Boolean(part.text?.trim()) || (part.content ?? []).some(saysAnything);

/** The server checks this too. Here it guards against anything saved before a rule existed. */
export const safeLink = (href: unknown): href is string => {
  if (typeof href !== "string") return false;
  try {
    return ["http:", "https:", "mailto:"].includes(new URL(href).protocol);
  } catch {
    return false;
  }
};

const TAGS: Record<string, string> = {
  paragraph: "p",
  bulletList: "ul",
  listItem: "li",
  blockquote: "blockquote",
};
const MARKS: Record<string, string> = { bold: "strong", italic: "em", strike: "s", code: "code" };

function words(part: Part): ReactNode {
  let out: ReactNode = part.text;
  for (const mark of part.marks ?? []) {
    const href = mark.attrs?.href;
    if (mark.type === "link" && safeLink(href)) {
      out = (
        <a href={href} target="_blank" rel="noopener noreferrer nofollow">
          {out}
        </a>
      );
    } else if (MARKS[mark.type]) out = createElement(MARKS[mark.type] as string, null, out);
  }
  return out;
}

function draw(part: Part, named: Named[]): ReactNode {
  // Parts have no identity of their own, and shown text is replaced as a whole
  const inside = part.content?.map((p, i) => <Fragment key={String(i)}>{draw(p, named)}</Fragment>);
  switch (part.type) {
    case "text":
      return words(part);
    case "mention":
      return <span className="mention">@{nameIn(named, part.attrs)}</span>;
    case "hardBreak":
      return <br />;
    case "horizontalRule":
      return <hr />;
    case "codeBlock":
      return (
        <pre>
          <code>{inside}</code>
        </pre>
      );
    case "orderedList":
      return <ol start={Number(part.attrs?.start ?? 1)}>{inside}</ol>;
    case "heading": {
      // The page and the panel have the first two levels
      const level = Math.min(Math.max(Number(part.attrs?.level) || 1, 1), 3);
      return createElement(`h${level + 2}`, { "data-size": level }, inside);
    }
    case "paragraph":
      return <p>{inside ?? <br />}</p>;
    default:
      return TAGS[part.type ?? ""]
        ? createElement(TAGS[part.type ?? ""] as string, null, inside)
        : null;
  }
}

export function RichText({ doc, named = [] }: { doc: RichTextDoc; named?: Named[] }) {
  const parts = (doc as Part).content ?? [];
  return (
    <div className="rich">
      {parts.map((p, i) => (
        <Fragment key={String(i)}>{draw(p, named)}</Fragment>
      ))}
    </div>
  );
}
