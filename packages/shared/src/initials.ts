/** Two-letter initials for a person or organization tile. */
export function initialsOf(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "?";
  const first = [...(words[0] as string)][0] ?? "?";
  if (words.length === 1) return first.toUpperCase();
  const last = [...(words[words.length - 1] as string)][0] ?? "";
  return (first + last).toUpperCase();
}
