import type { Task } from "@stratum/api-client";
import { expect, test } from "vitest";
import { keepSame, place, rankBeside } from "./order.ts";

const task = (id: string, rank: string, more: Partial<Task> = {}) =>
  ({ id, rank, version: 1, title: id, label_ids: [], ...more }) as Task;
const list = [task("a", "h1"), task("b", "h2"), task("c", "h3")];
const [a, b, c] = list as [Task, Task, Task];
const put = (t: Task, side: "before" | "after", by: Task) =>
  place(list, { ...t, rank: rankBeside(list, t, { side, task_id: by.id }) })?.map((x) => x.id);

test("a moved task shows in its new place before the server answers", () => {
  expect(put(c, "before", a)).toEqual(["c", "a", "b"]);
  expect(put(c, "after", a)).toEqual(["a", "c", "b"]);
  expect(put(a, "before", c)).toEqual(["b", "a", "c"]);
  expect(put(a, "after", c)).toEqual(["b", "c", "a"]);
  expect(rankBeside(list, a, undefined)).toBe("h1");
});

test("tasks that did not change stay the same objects when others move", () => {
  const next = keepSame(list, [{ ...c }, { ...a }, { ...b, title: "new" }]);
  expect(next[0]).toBe(c);
  expect(next[1]).toBe(a);
  expect(next[2]).not.toBe(b);
  expect(keepSame(list, structuredClone(list))).toBe(list);
});
