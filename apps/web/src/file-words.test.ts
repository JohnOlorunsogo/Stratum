import { expect, test } from "vitest";
import { kindOf, sayCheck, saySize, sayState } from "./file-words.ts";

test("file endings map to glass tile kinds without regard to case", () => {
  expect(kindOf("photo.PNG")).toBe("image");
  expect(kindOf("hero.jpeg")).toBe("image");
  expect(kindOf("scan.tiff")).toBe("image");
  expect(kindOf("clip.MP4")).toBe("video");
  expect(kindOf("take.mov")).toBe("video");
  expect(kindOf("voice.M4A")).toBe("audio");
  expect(kindOf("mix.flac")).toBe("audio");
  expect(kindOf("Plan.PDF")).toBe("pdf");
  expect(kindOf("brief.v2.DOCX")).toBe("document");
  expect(kindOf("Notes.md")).toBe("document");
  expect(kindOf("budget.XLSX")).toBe("sheet");
  expect(kindOf("rates.csv")).toBe("sheet");
  expect(kindOf("deck.PPTX")).toBe("slides");
  expect(kindOf("pitch.key")).toBe("slides");
  expect(kindOf("home.FIG")).toBe("design");
  expect(kindOf("poster.psd")).toBe("design");
  expect(kindOf("backup.tar.GZ")).toBe("archive");
  expect(kindOf("bundle.7z")).toBe("archive");
  expect(kindOf("README")).toBe("other");
  expect(kindOf(".gitignore")).toBe("other");
  expect(kindOf("trailing.")).toBe("other");
  expect(kindOf("script.py")).toBe("other");
});

test("sizes read like in the systems people use", () => {
  const said = [1, 999, 1000, 1500, 9_960, 24_800, 999_600, 5_368_709_120].map(saySize);
  expect(said).toEqual([
    "1 byte",
    "999 bytes",
    "1 KB",
    "1.5 KB",
    "10 KB",
    "25 KB",
    "1 MB",
    "5.4 GB",
  ]);
});

test("a file says why it cannot be opened, and nothing when it can", () => {
  expect(sayState({ state: "ready", blocked_for: null })).toBeNull();
  expect(sayState({ state: "scanning", blocked_for: null })).toBe("Being checked for viruses");
  expect(sayState({ state: "blocked", blocked_for: "virus" })).toContain("virus");
  expect(sayCheck("whole")).toBeNull();
  expect(sayCheck("locked")).toContain("password");
});
