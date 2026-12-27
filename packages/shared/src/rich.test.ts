import { expect, test } from "vitest";
import { fromWords, type Named, safeLink, saysAnything, toWords } from "./rich.ts";

const ann: Named = { kind: "user", id: "1", name: "Ann" };
const lee: Named = { kind: "user", id: "2", name: "Ann Lee" };
const crew: Named = { kind: "team", id: "3", name: "Crew" };
const named = [ann, lee, crew];

test("words become paragraphs that name people", () => {
  const doc = fromWords("Hi @Ann Lee, and @Crew\n\n@Nobody knows", named);
  expect(doc).toEqual({
    type: "doc",
    content: [
      {
        type: "paragraph",
        content: [
          { type: "text", text: "Hi " },
          { type: "mention", attrs: { kind: "user", id: "2" } },
          { type: "text", text: ", and " },
          { type: "mention", attrs: { kind: "team", id: "3" } },
        ],
      },
      { type: "paragraph" },
      { type: "paragraph", content: [{ type: "text", text: "@Nobody knows" }] },
    ],
  });
  expect(toWords(doc, named)).toBe("Hi @Ann Lee, and @Crew\n\n@Nobody knows");
});

test("what plain words would lose is not turned into them", () => {
  const paragraph = (part: object) => ({
    type: "doc",
    content: [{ type: "paragraph", content: [part] }],
  });
  expect(toWords(paragraph({ type: "text", text: "a", marks: [{ type: "bold" }] }), [])).toBeNull();
  expect(toWords({ type: "doc", content: [{ type: "bulletList" }] }, [])).toBeNull();
  // Someone who left has no name to write
  expect(
    toWords(paragraph({ type: "mention", attrs: { kind: "user", id: "9" } }), named),
  ).toBeNull();
});

test("nothing but space says nothing", () => {
  expect(saysAnything(fromWords(" \n ", []))).toBe(false);
  expect(saysAnything(fromWords("@Ann", named))).toBe(true);
});

test("only links that open a page or a letter", () => {
  expect(safeLink("https://example.test")).toBe(true);
  expect(safeLink("javascript:alert(1)")).toBe(false);
});
