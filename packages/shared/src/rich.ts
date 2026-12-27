/** Rich text without a way to show it: what is in it, and turning plain words into it and back. */

export interface Part {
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

export const nameIn = (named: Named[], attrs: Part["attrs"]) =>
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

/** Lines become paragraphs, and "@Ada Lindqvist" names her if she is among those picked. */
export function fromWords(typed: string, picked: Named[]): RichTextDoc {
  // The longest name first: "@Ann Lee" is not Ann
  const names = [...picked].sort((a, b) => b.name.length - a.name.length);
  const line = (text: string): Part[] => {
    const parts: Part[] = [];
    let plain = "";
    const flush = () => {
      if (plain) parts.push({ type: "text", text: plain });
      plain = "";
    };
    for (let at = 0; at < text.length; ) {
      const who = text[at] === "@" && names.find((n) => text.startsWith(n.name, at + 1));
      if (who) {
        flush();
        parts.push({ type: "mention", attrs: { kind: who.kind, id: who.id } });
        at += who.name.length + 1;
      } else plain += text[at++];
    }
    flush();
    return parts;
  };
  return {
    type: "doc",
    content: typed
      .trim()
      .split("\n")
      .map((text) => {
        const content = line(text);
        return content.length > 0 ? { type: "paragraph", content } : { type: "paragraph" };
      }),
  };
}

/** The same words to change them, or null when plain words would lose something, like a list. */
export function toWords(doc: RichTextDoc, named: Named[]): string | null {
  const lines: string[] = [];
  for (const block of (doc as Part).content ?? []) {
    if (block.type !== "paragraph") return null;
    let text = "";
    for (const part of block.content ?? []) {
      if (part.type === "text" && !part.marks?.length) text += part.text ?? "";
      else if (part.type === "mention") {
        const name = nameIn(named, part.attrs);
        if (name === "someone") return null;
        text += `@${name}`;
      } else return null;
    }
    lines.push(text);
  }
  return lines.join("\n");
}
