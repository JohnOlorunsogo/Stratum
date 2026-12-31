import { expect, test } from "vitest";
import { leavesFacts, placeOf, readTokens, sayFeature, sayWhy } from "./ai-words.ts";

test("every end of a request is explained", () => {
  // From `WhyNot` in services/core/src/core/ai/runs.py, and `Why` in talk.py
  const all =
    "off limit gone address key model money busy slow down no_access no_model late too_much no_answer not_good crashed";
  const said = all.split(" ").map(sayWhy);
  expect(new Set(said).size).toBe(said.length);
  expect(said).not.toContain(sayWhy("something new"));
  for (const words of [...said, sayWhy(null), sayWhy("odd")]) expect(words).toMatch(/\.$/);
  expect(["not_good", "no_answer", "slow", null].map(leavesFacts)).toEqual([
    true,
    true,
    false,
    false,
  ]);
});

test("a place is named so that people know it", () => {
  expect(placeOf({ box: "Our box", address: null })).toBe("Our box");
  expect(placeOf({ box: null, address: "https://api.example.com/v1" })).toBe("api.example.com");
  expect(placeOf({ box: null, address: "odd" })).toBe("odd");
});

test("tokens are read however people part them", () => {
  for (const typed of ["5000000", "5,000,000", "5.000.000", "5 000 000", " 5’000’000 "])
    expect(readTokens(typed), typed).toBe(5_000_000);
  expect(readTokens("0")).toBe(0);
  for (const typed of ["", "5 million", "5,00", "-1", "1.5", "9999999999999"])
    expect(readTokens(typed), typed).toBeUndefined();
});

test("a feature of a newer version has a name too", () => {
  expect(sayFeature("status_draft")).toBe("Status drafts");
  expect(sayFeature("later")).toBe("Something else");
});
