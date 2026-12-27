/** Shows rich text. It is a tree of known parts, never HTML, and anything unknown is left out. */
import { type Named, nameIn, type Part, type RichTextDoc, safeLink } from "@stratum/shared/rich";
import { createElement, Fragment, type ReactNode } from "react";

export {
  type Named,
  type RichTextDoc,
  safeLink,
  saysAnything,
  withNames,
} from "@stratum/shared/rich";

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
