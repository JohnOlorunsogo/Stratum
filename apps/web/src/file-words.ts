/** What is said about files. */
import type { VersionView } from "@stratum/api-client";

const UNITS = ["bytes", "KB", "MB", "GB"];

/** In thousands, as the systems people use show it. */
export function saySize(bytes: number): string {
  if (bytes === 1) return "1 byte";
  let size = bytes;
  let unit = 0;
  while (Math.round(size) >= 1000 && unit < UNITS.length - 1) {
    size /= 1000;
    unit++;
  }
  const digits = unit > 0 && size < 9.95 ? 1 : 0;
  return `${size.toLocaleString("en", { maximumFractionDigits: digits })} ${UNITS[unit]}`;
}

const BLOCKED: Record<NonNullable<VersionView["blocked_for"]>, string> = {
  virus: "Blocked: a virus was found in it",
  program: "Blocked: it is a program",
  too_complex: "Blocked: it is packed too deeply to be checked",
  lost: "Blocked: its content was lost on the way. Upload it again",
};

/** Where a version stands. Null when there is nothing to say: it can be opened. */
export function sayState(v: Pick<VersionView, "state" | "blocked_for">): string | null {
  if (v.state === "scanning") return "Being checked for viruses";
  if (v.state === "blocked") return v.blocked_for ? BLOCKED[v.blocked_for] : "Blocked";
  return null;
}

/** What the check could not promise. */
export function sayCheck(checked: VersionView["checked"]): string | null {
  if (checked === "locked")
    return "It is protected by a password, so the virus check could not look inside.";
  if (checked === "parts") return "It is so large that it was checked for viruses in parts.";
  return null;
}
