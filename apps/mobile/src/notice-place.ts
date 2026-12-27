/** Where a notice leads: the same addresses that emails and pushes carry. */
import type { NoticeView } from "@stratum/api-client";

export function placeOf(org: string, n: NoticeView): string {
  const home = `/o/${org}`;
  const project = `${home}/p/${n.project_id}`;
  const comment = n.comment_id ? `comment=${n.comment_id}` : "";
  const [about] = n.about_ids;
  const ask = (...parts: string[]) => {
    const some = parts.filter(Boolean).join("&");
    return some && `?${some}`;
  };
  if (n.portal) {
    const thing = n.about !== "project" && n.count === 1 ? `${n.about}=${about}` : "";
    return `${home}/portal/${n.project_id}${ask(thing, comment)}`;
  }
  if (n.kind === "client") return `${project}/client`;
  if (n.about === "timesheet") {
    if (n.what === "submitted") return `${home}/approvals`;
    const week = n.subjects[0]?.week_on;
    return `${home}/time${ask(week ? `week=${week}` : "")}`;
  }
  if (n.kind === "budget") return `${project}/budget`;
  if (n.about === "project") return `${project}/activity${ask(comment)}`;
  if (n.about === "file") return `${project}/files${ask(`file=${about}`, comment)}`;
  // Of several tasks, the first. The rest is in My Work
  return `${project}${ask(`task=${about}`, comment)}`;
}
