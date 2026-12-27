import { expect, test } from "vitest";
import { sayDone } from "./activity-words.ts";

const say = (kind: string, changed: string[] = [], about: "task" | "project" = "task") =>
  sayDone({ kind, changed, about });

test("what happened is said in words", () => {
  expect(say("work.task.changed", ["status_id"])).toBe("changed the status of");
  expect(say("work.task.changed", ["start_on", "due_on", "owner_id"])).toBe(
    "changed the start, the due date and the owner of",
  );
  // Two of the project's own fields are not named twice, and nothing shows a raw name
  expect(say("work.task.changed", ["custom", "custom", "new_thing"])).toBe(
    "changed a field and something of",
  );
  expect(say("collab.comment.added", [], "project")).toBe("commented on the project");
  expect(say("work.unheard.of")).toBe("changed something");
});
