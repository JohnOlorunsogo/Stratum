import type { Task } from "@stratum/api-client";
import { readDuration, sayDuration } from "@stratum/shared/duration";
import { tidy } from "@stratum/ui/editor";
import { expect, test } from "vitest";
import { outline } from "./outline.ts";
import { sayRule, weekdayOf } from "./repeat-words.ts";

test("durations are read the way people write them", () => {
  const hours: Record<string, number> = {
    "2h 30m": 2.5,
    "2h30m": 2.5,
    "2 hours 30 minutes": 2.5,
    "90m": 1.5,
    "1:30": 1.5,
    "1,5": 1.5,
    "1.5h": 1.5,
    "8": 8,
    "0": 0,
  };
  for (const [typed, h] of Object.entries(hours)) expect(readDuration(typed), typed).toBe(h * 3600);
  expect(readDuration("  ")).toBeNull();
  for (const bad of ["soon", "2h later", "-3", "1:75", "999999999h", "h"])
    expect(readDuration(bad), bad).toBeUndefined();
});

test("a duration reads back as itself", () => {
  expect(sayDuration(9000)).toBe("2h 30m");
  expect(sayDuration(7200)).toBe("2h");
  expect(sayDuration(300)).toBe("5m");
  expect(sayDuration(0)).toBe("0m");
});

test("subtasks follow their parent, and none is lost", () => {
  const task = (id: string, parent_id: string | null = null) => ({ id, parent_id }) as Task;
  const { tasks, levels } = outline([
    task("a"),
    task("b"),
    task("a2", "a"),
    task("a1x", "a1"),
    task("a1", "a"),
    task("lone", "elsewhere"),
  ]);
  expect(tasks.map((t) => t.id)).toEqual(["a", "a2", "a1", "a1x", "b", "lone"]);
  expect(levels.get("a1x")).toBe(3);
  expect(levels.get("lone")).toBe(1);
});

test("pasted text keeps only what the server accepts", () => {
  const link = (href: string) => ({ type: "link", attrs: { href, target: "_blank", rel: "x" } });
  const text = (href: string) => ({ type: "text", text: "x", marks: [link(href)] });
  expect(
    tidy({
      type: "doc",
      content: [
        { type: "codeBlock", attrs: { language: "js" }, content: [{ type: "text", text: "x" }] },
        { type: "paragraph", content: [text("https://a.test"), text("tel:123")] },
      ],
    }),
  ).toEqual({
    type: "doc",
    content: [
      { type: "codeBlock", content: [{ type: "text", text: "x" }] },
      {
        type: "paragraph",
        content: [
          { type: "text", text: "x", marks: [{ type: "link", attrs: { href: "https://a.test" } }] },
          { type: "text", text: "x" },
        ],
      },
    ],
  });
});

test("how a task repeats reads as a sentence", () => {
  const rule = { unit: "week", every: 1, weekdays: [0], until: null } as const;
  const say = (more: object) => sayRule({ ...rule, weekdays: [0], ...more });
  expect(say({})).toBe("Every week on Monday");
  expect(say({ every: 2, weekdays: [0, 3], until: "2027-03-04" })).toBe(
    "Every 2 weeks on Monday and Thursday, until Mar 4, 2027",
  );
  expect(say({ weekdays: [0, 2, 4] })).toBe("Every week on Monday, Wednesday and Friday");
  expect(say({ unit: "day", weekdays: [] })).toBe("Every working day");
  expect(say({ unit: "month", every: 3, weekdays: [] })).toBe("Every 3 months");
  expect(weekdayOf("2027-03-01")).toBe(0);
  expect(weekdayOf("2027-03-07")).toBe(6);
});
