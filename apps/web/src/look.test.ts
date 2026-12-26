import type { ProjectView, Task } from "@stratum/api-client";
import { expect, test } from "vitest";
import { groupsOf, narrows, readLook, sameLook, withoutFilter } from "./look.ts";

test("an address can hold anything, and only what makes sense counts", () => {
  for (const odd of [null, 5, "x", [], { q: "", status: [], priority: "1", due: "soon", x: 1 }])
    expect(readLook(odd)).toEqual({});
  expect(readLook({ status: ["a", 5, ""], priority: [0, 9, 1.5], sort: "-due_on" })).toEqual({
    status: ["a"],
    priority: [0],
    sort: "-due_on",
  });
  // The usual columns are no choice, but none at all is one
  expect(readLook({ columns: ["number", "status", "owner", "due_on"] })).toEqual({});
  expect(readLook({ columns: [] })).toEqual({ columns: [] });
});

test("a saved view is the same as its look in the address", () => {
  const saved = { q: null, status: ["a"], owner: [], label: [], field: [], sort: null, due: null };
  expect(sameLook(saved, { status: ["a"] })).toBe(true);
  expect(sameLook({ sort: "title", status: ["a"] }, { status: ["a"], sort: "title" })).toBe(true);
  expect(sameLook(saved, { status: ["a", "b"] })).toBe(false);
});

test("only a filter hides tasks", () => {
  expect(narrows({ sort: "title", group: "status", columns: [] })).toBe(false);
  expect(narrows({ q: "x" })).toBe(true);
  expect(withoutFilter({ q: "x", due: "today", sort: "title" })).toEqual({ sort: "title" });
});

test("groups come in their usual order, with the empty value last", () => {
  const view = {
    statuses: [
      { id: "s1", name: "Backlog" },
      { id: "s2", name: "Done" },
    ],
    fields: [{ id: "f", name: "Phase", kind: "choice", choices: [{ id: "c", name: "Draft" }] }],
  } as unknown as ProjectView;
  const task = (id: string, status_id: string, owner_id: string | null, custom = {}) =>
    ({ id, status_id, owner_id, custom }) as Task;
  const tasks = [task("1", "s2", null), task("2", "s1", "b", { f: "c" }), task("3", "s2", "a")];
  const shape = (by: string) =>
    groupsOf(tasks, by, view, (id) => ({ a: "Zoe", b: "Al" })[id] ?? id).map(
      (g) => `${g.text}: ${g.tasks.map((t) => t.id).join()}`,
    );
  expect(shape("status")).toEqual(["Backlog: 2", "Done: 1,3"]);
  expect(shape("owner")).toEqual(["Al: 2", "Zoe: 3", "No owner: 1"]);
  expect(shape("f")).toEqual(["Draft: 2", "No phase: 1,3"]);
});
