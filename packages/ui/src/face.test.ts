import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Face, initialsOf } from "./face.tsx";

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

describe("Face", () => {
  it("renders a decorative tile with the requested size", () => {
    const html = renderToStaticMarkup(createElement(Face, { name: "Ada Lindqvist" }));
    expect(html).toContain('class="face"');
    expect(html).toContain('data-size="30"');
    expect(html).toContain('aria-hidden="true"');
    expect(html).toContain(">AL<");

    const small = renderToStaticMarkup(createElement(Face, { name: "Ben", size: 24 }));
    expect(small).toContain('data-size="24"');
    expect(small).toContain(">B<");
  });
  it("shows a picture in place of the initials", () => {
    const picture = "data:image/webp;base64,AAAA";
    const html = renderToStaticMarkup(createElement(Face, { name: "Ada Lindqvist", picture }));
    expect(html).toContain(`src="${picture}"`);
    expect(html).toContain('alt=""');
    expect(html).not.toContain("AL");
  });
});
