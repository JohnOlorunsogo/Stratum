import { expect, test } from "vitest";
import description from "../../../packages/api-client/openapi.json";
import { type Description, endpoints, sayType } from "./api-words.ts";

const real = description as unknown as Description;

test("types are said as a person would", () => {
  expect(sayType({ anyOf: [{ type: "string", format: "date" }, { type: "null" }] })).toBe(
    "date or null",
  );
  expect(sayType({ type: "array", items: { $ref: "#/components/schemas/core__work__Kind" } })).toBe(
    "list of Kind",
  );
  expect(sayType({ enum: ["on", "off"] })).toBe('"on" or "off"');
});

test("the page has what a key opens, and nothing else", () => {
  const all = [...endpoints(real).values()].flat();
  const create = all.find((e) => e.id === "createTask");
  expect(create?.path).toBe("/v1/orgs/{org_id}/tasks");
  expect(create?.body.find((f) => f.name === "title")).toMatchObject({ required: true });
  expect(create?.answer.map((f) => f.name)).toContain("version");
  expect(all.find((e) => e.id === "createApiKey")).toBeUndefined();
  expect(all.length).toBeGreaterThan(150);
});
