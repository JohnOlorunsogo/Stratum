import { expect, test } from "vitest";
import { GROUPS, PAGES } from "./pages.ts";
import { GUIDES, guideFor } from "./where.ts";
import { type DocPage, find, pieces, textsOf } from "./words.ts";

const slugs = new Set(PAGES.map((p) => p.slug));
const everyText = PAGES.flatMap((page) =>
  page.sections.flatMap((s) =>
    s.body.flatMap((b) => textsOf(b).map((text) => ({ at: `${page.slug}#${s.id}`, text }))),
  ),
);

test("each page and section has an address of its own", () => {
  expect(slugs.size).toBe(PAGES.length);
  for (const g of GROUPS) expect(g.pages.length, g.title).toBeGreaterThan(0);
  for (const page of PAGES) {
    const ids = page.sections.map((s) => s.id);
    expect(new Set(ids).size, page.slug).toBe(ids.length);
    for (const id of [page.slug, ...ids]) expect(id).toMatch(/^[a-z0-9]+(-[a-z0-9]+)*$/);
  }
});

test("every page is written", () => {
  for (const page of PAGES) {
    expect(page.about, page.slug).toMatch(/\.$/);
    expect(page.sections.length, page.slug).toBeGreaterThan(1);
    for (const s of page.sections) expect(s.body.length, `${page.slug}#${s.id}`).toBeGreaterThan(0);
  }
  expect(everyText.filter((t) => /TODO/.test(t.text))).toEqual([]);
});

test("every link leads somewhere", () => {
  const broken = everyText.flatMap(({ at, text }) =>
    pieces(text).flatMap((p) => {
      if (p.kind !== "link" || /^https:\/\//.test(p.to) || p.to === "/api") return [];
      const [slug, id] = p.to.split("#");
      const page = PAGES.find((d) => d.slug === slug);
      const there = page && (id === undefined || page.sections.some((s) => s.id === id));
      return there ? [] : [`${at} to ${p.to}`];
    }),
  );
  expect(broken).toEqual([]);
});

test("no mark is left open, and every row fits its table", () => {
  const open = everyText.filter(({ text }) =>
    pieces(text).some((p) => p.kind === "text" && /\*\*|`|\]\(/.test(p.text)),
  );
  expect(open).toEqual([]);
  for (const page of PAGES) {
    for (const s of page.sections) {
      for (const b of s.body) {
        if (typeof b === "string") continue;
        // Lists are drawn by their text, so the same one twice would be lost
        const keys =
          "table" in b
            ? b.table.rows.map((r) => r[0])
            : "terms" in b
              ? b.terms.map((t) => t[0])
              : textsOf(b);
        expect(new Set(keys).size, `${page.slug}#${s.id}`).toBe(keys.length);
        if (!("table" in b)) continue;
        for (const row of b.table.rows)
          expect(row, `${page.slug}#${s.id}`).toHaveLength(b.table.head.length);
      }
    }
  }
});

test("each screen names a page that is there", () => {
  for (const slug of GUIDES) expect(slugs, slug).toContain(slug);
  expect(guideFor("/account")).toBe("your-account");
  expect(guideFor("/organizations")).toBe("getting-started");
  expect(guideFor("/o/1")).toBe("my-work");
  expect(guideFor("/o/1/")).toBe("my-work");
  expect(guideFor("/o/1/time")).toBe("time");
  expect(guideFor("/o/1/clients/2")).toBe("clients");
  expect(guideFor("/o/1/portal/2")).toBe("client-portal");
  expect(guideFor("/o/1/p/2")).toBe("tasks");
  expect(guideFor("/o/1/p/2", "gantt")).toBe("planning");
  expect(guideFor("/o/1/p/2/budget", "gantt")).toBe("budget");
  expect(guideFor("/o/1/something-new")).toBe("getting-started");
});

const page: DocPage = {
  slug: "a",
  title: "Time",
  glyph: "my-time",
  about: "About.",
  sections: [
    {
      id: "one",
      title: "The week",
      body: ["Press **Submit week** when `done`, or read [more](b#c)."],
    },
    { id: "two", title: "Submit", body: [{ code: "x **y**" }] },
  ],
};

test("a search needs every word, and puts titles first", () => {
  expect(find([page], "  ")).toEqual([]);
  expect(find([page], "submit").map((f) => f.section.id)).toEqual(["two", "one"]);
  expect(find([page], "SUBMIT when").map((f) => f.section.id)).toEqual(["one"]);
  expect(find([page], "submit nothing")).toEqual([]);
  // Marks are not part of what is said, but code is as it stands
  expect(find([page], "week when")[0]?.says).toBe("Press Submit week when done, or read more.");
  expect(find([page], "**y**").map((f) => f.section.id)).toEqual(["two"]);
});
