import { naming } from "../src/naming.ts";

test("a name is being typed only right after an @", () => {
  expect(naming("Hi @An")).toBe("An");
  expect(naming("@")).toBe("");
  expect(naming("@Ann Le")).toBe("Ann Le");
  expect(naming("ann@example")).toBeNull();
  expect(naming("no one")).toBeNull();
});
