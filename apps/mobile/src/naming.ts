/** What stands after the last @, if a name may be being typed there. */
export const naming = (typed: string): string | null =>
  /(?:^|\s)@([^@\n]{0,40})$/.exec(typed)?.[1] ?? null;
