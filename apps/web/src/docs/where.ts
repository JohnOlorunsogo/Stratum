/** Which page of the documentation explains the screen at an address. Kept apart from the pages
 * themselves, so the menu can ask without loading all of them. */

const IN_ORGANIZATION: Record<string, string> = {
  "": "my-work",
  dashboard: "dashboard",
  search: "finding-your-way",
  notifications: "notifications",
  projects: "projects",
  "new-project": "projects",
  clients: "clients",
  teams: "people-and-teams",
  templates: "templates",
  import: "import",
  time: "time",
  approvals: "time-approvals",
  billing: "billing",
  rates: "rates",
  people: "people-and-teams",
  settings: "organization-settings",
  ai: "ai",
  plan: "plan",
  "api-keys": "api",
  audit: "audit-log",
  portal: "client-portal",
};

const IN_PROJECT: Record<string, string> = {
  "": "tasks",
  overview: "projects",
  members: "projects",
  files: "files",
  activity: "comments",
  client: "clients",
  budget: "budget",
  trash: "projects",
  setup: "project-setup",
};

const SHOWN: Record<string, string> = { gantt: "planning", board: "views", calendar: "views" };

export function guideFor(pathname: string, show?: string): string {
  if (pathname.startsWith("/account")) return "your-account";
  const [, o, , place = "", project, page = ""] = pathname.split("/");
  if (o !== "o") return "getting-started";
  if (place === "p" && project) {
    return (page === "" && show && SHOWN[show]) || (IN_PROJECT[page] ?? "projects");
  }
  return IN_ORGANIZATION[place] ?? "getting-started";
}

/** Every page it can name. */
export const GUIDES = [
  ...new Set([
    "your-account",
    "getting-started",
    ...Object.values(IN_ORGANIZATION),
    ...Object.values(IN_PROJECT),
    ...Object.values(SHOWN),
  ]),
];
