import { expect, test } from "vitest";
import { isEnough, marked } from "./marked.ts";

const said = (text: string, typed: string) =>
  marked(text, typed)
    .map((p) => (p.found ? `[${p.text}]` : p.text))
    .join("");

test("words by how they begin, without case and accents", () => {
  expect(said("Crème brûlée, twice", "CREME bru")).toBe("[Crème] [brûlée], twice");
  expect(said("Unposted posters", "post")).toBe("Unposted [posters]");
  expect(said("Move logo_final.png", "final")).toBe("Move logo_[final].png");
  expect(said("Nothing here", "poster")).toBe("Nothing here");
  expect(marked("", "x")).toEqual([]);
});

test("nothing is lost", () => {
  const text = " a  b-c (d) ";
  expect(
    marked(text, "b d")
      .map((p) => p.text)
      .join(""),
  ).toBe(text);
});

test("one letter is too little", () => {
  expect(["", " a ", "- *"].some(isEnough)).toBe(false);
  expect(["ab", "a b", "é2"].every(isEnough)).toBe(true);
});
