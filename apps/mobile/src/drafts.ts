/** Words not sent yet, by where they go. Kept while other screens are looked at. */
export const drafts = new Map<string, string>();
export const dropDrafts = () => drafts.clear();
