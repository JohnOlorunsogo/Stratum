/** Turns an address of the web app into a place in this one. Pushes carry the same addresses as
 * emails do. Null for what only the web shows. */

const ID = "[0-9a-f-]{36}";
const PLACE = new RegExp(`^/o/(${ID})(?:/([a-z]+)(?:/(${ID}))?(/[a-z]+)?)?/?$`);

export function whereTo(path: string): string | null {
  const [page = "", query = ""] = path.split("#")[0]?.split("?") ?? [];
  const found = PLACE.exec(page);
  if (!found) return null;
  const [, org, kind, id, below] = found;
  const asked = new URLSearchParams(query);
  const own = (name: string) => {
    const value = asked.get(name) ?? "";
    return new RegExp(`^${ID}$`).test(value) ? value : null;
  };
  const comment = own("comment");
  const at = comment ? `comment=${comment}` : "";
  const home = `/o/${org}`;
  if (!kind) return home;
  if (kind === "notifications" && !below) return `${home}/notices`;
  if (kind === "approvals") return `${home}/approvals`;
  if (kind === "time") {
    const week = asked.get("week") ?? "";
    return `${home}/time${/^\d{4}-\d\d-\d\d$/.test(week) ? `?week=${week}` : ""}`;
  }
  if (kind === "p" && id && !below) {
    const task = own("task");
    return task ? `${home}/task/${task}${at && `?${at}`}` : null;
  }
  if (kind === "portal" && !id) return home;
  if (kind === "portal" && id) {
    const about = (["task", "file"] as const).flatMap((n) => (own(n) ? [`${n}=${own(n)}`] : []));
    const search = [...about, ...(at ? [at] : [])].join("&");
    return `${home}/portal/${id}${search && `?${search}`}`;
  }
  return null;
}
