import type { Starter } from "@stratum/api-client";
import { expect, test } from "vitest";
import { byField, findStarters, sayOutline } from "./starter-words.ts";

const plan = (name: string, category: string, words: string[], description = ""): Starter => ({
  key: name.toLowerCase(),
  name,
  category,
  words,
  description,
  outline: { tasks: 1, days: 1, roles: [] },
});
const all = [
  plan("Build a house", "Construction", ["contractor"]),
  plan("Conference", "Events", ["summit"], "Speakers and a venue."),
  plan("Open a café", "Hospitality", ["coffee shop"]),
  plan("Wedding", "Events", ["party", "house party"]),
];
const names = (typed: string) => findStarters(all, typed).map((s) => s.name);

test("a plan is found by its name, by what else it is called, by its field and by what it says", () => {
  expect(names("wedding")).toEqual(["Wedding"]);
  expect(names("Summit")).toEqual(["Conference"]);
  expect(names("events")).toEqual(["Conference", "Wedding"]);
  expect(names("venue")).toEqual(["Conference"]);
});

test("the ones named like it come first", () => {
  expect(names("house")).toEqual(["Build a house", "Wedding"]);
});

test("every word counts, in any order, with or without accents", () => {
  expect(names("shop cafe")).toEqual(["Open a café"]);
  expect(names("house venue")).toEqual([]);
  expect(names("  ")).toHaveLength(4);
});

test("fields keep their order and their plans", () => {
  expect([...byField(all)].map(([field, plans]) => [field, plans.length])).toEqual([
    ["Construction", 1],
    ["Events", 2],
    ["Hospitality", 1],
  ]);
});

test("a plan is summed up in one line", () => {
  expect(sayOutline({ tasks: 1, days: null, roles: [] })).toBe("1 task, 0 roles");
  expect(sayOutline({ tasks: 23, days: 40, roles: [] })).toBe(
    "23 tasks over 40 working days, 0 roles",
  );
});
