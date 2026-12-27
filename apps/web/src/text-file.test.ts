import { expect, test } from "vitest";
import { decoded } from "./text-file.ts";

const bytes = (...b: number[]) => new Uint8Array(b).buffer;

test("each way a spreadsheet saves an accent reads the same", () => {
  expect(decoded(bytes(0xc3, 0xa9))).toBe("é");
  expect(decoded(bytes(0xef, 0xbb, 0xbf, 0xc3, 0xa9))).toBe("é");
  expect(decoded(bytes(0xe9))).toBe("é");
  expect(decoded(bytes(0xff, 0xfe, 0xe9, 0x00))).toBe("é");
  expect(decoded(bytes())).toBe("");
});
