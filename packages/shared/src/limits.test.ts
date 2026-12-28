import { expect, test } from "vitest";
import openapi from "../../api-client/openapi.json" with { type: "json" };
import { LONGEST_NOTE } from "./limits.ts";

const { NewTime, TimeChange, Correction, Returning } = openapi.components.schemas;

test("the forms allow a note as long as the API takes, and no longer", () => {
  expect(NewTime.properties.note.anyOf[0]?.maxLength).toBe(LONGEST_NOTE);
  expect(TimeChange.properties.note.anyOf[0]?.maxLength).toBe(LONGEST_NOTE);
  expect(Correction.properties.note.maxLength).toBe(LONGEST_NOTE);
  expect(Returning.properties.reason.maxLength).toBe(LONGEST_NOTE);
});
