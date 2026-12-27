import type { NoticeView } from "@stratum/api-client";
import { expect, test } from "vitest";
import { sayNotice, sayWho } from "./notice-words.ts";

const task = { id: "t", title: "Paint", number: 3, status: "Done", due_on: "2026-03-09" };
const say = (n: Partial<NoticeView>) => {
  const s = sayNotice({
    kind: "assigned",
    what: "",
    count: 1,
    actors: ["Ada"],
    subjects: [{ ...task, week_on: null, person: null }],
    project: "Harbor",
    ...n,
  });
  return [s.who, s.before, s.many ?? "X", s.after].filter(Boolean).join(" ");
};

test("who did it", () => {
  expect(sayWho([])).toBe("Someone");
  expect(sayWho(["Ada", "Ben"])).toBe("Ada and Ben");
  expect(sayWho(["Ada", "Ben", "Cleo"])).toBe("Ada and 2 others");
});

test("what happened", () => {
  expect(say({})).toBe("Ada gave you X");
  expect(say({ count: 4 })).toBe("Ada gave you 4 tasks");
  expect(say({ kind: "status" })).toBe("Ada changed the status of X to Done");
  // Each of several can have another one
  expect(say({ kind: "status", count: 2 })).toBe("Ada changed the status of 2 tasks");
  expect(say({ kind: "due", what: "late", actors: [] })).toMatch(/^Late: X \(.*9.*\)$/);
  expect(say({ kind: "approval", what: "returned" })).toBe("Ada returned your time: X");
  expect(say({ kind: "client", what: "asked" })).toBe("Ada asks for your approval of X");
  expect(say({ kind: "client", what: "changes_requested", count: 2 })).toBe(
    "Ada asked for changes to 2 things",
  );
  expect(say({ kind: "budget", what: "80" })).toBe("The budget of X has reached 80%");
});
