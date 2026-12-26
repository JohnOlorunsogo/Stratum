/** The token an emailed link carries after the #, which browsers never send to a server.
 *
 * Read once when the page loads, then taken out of the address so it is not left in history. */
const PAGES = new Set(["/start", "/recover", "/invitation"]);
const onPage = () => PAGES.has(location.pathname);

let held = { page: "", token: "" };
if (onPage() && location.hash) {
  held = { page: location.pathname, token: location.hash.slice(1) };
  history.replaceState(history.state, "", location.pathname);
}

/** Only for the page it was sent for: another page would try it, and fail. */
export const tokenFor = (page: string): string => (held.page === page ? held.token : "");
export const tokenUsed = (): void => {
  held = { page: "", token: "" };
};

// A second link pasted into the same tab changes only the part after the #
addEventListener("hashchange", () => {
  if (onPage() && location.hash) location.reload();
});
