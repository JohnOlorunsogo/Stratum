import { describe, expect, it } from "vitest";
import { initialsOf } from "./initials.ts";

describe("initialsOf", () => {
  it("takes first and last words, handles single or empty names, and preserves whole characters", () => {
    expect(initialsOf("")).toBe("?");
    expect(initialsOf("   ")).toBe("?");
    expect(initialsOf("Ada")).toBe("A");
    expect(initialsOf("  ada  ")).toBe("A");
    expect(initialsOf("Ada Lindqvist")).toBe("AL");
    expect(initialsOf("Ada Maria Lindqvist")).toBe("AL");
    expect(initialsOf("élodie d'arc")).toBe("ÉD");
    expect(initialsOf("李 明")).toBe("李明");
    expect(initialsOf("𐐷𐐯𐑅 test")).toBe("𐐏T");
  });
});
