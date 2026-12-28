/** How a project stands: what is done, what is late, what comes next and what waits for the client.
 * Someone opens this between two meetings, so the four answers come first and the names after. */
import { data, type Part, type ProjectView } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { Help, Progress } from "@stratum/ui";
import { Core } from "@stratum/ui/art";
import { queryOptions, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { standing } from "./budget-words.ts";
import { approvalsQuery } from "./client-data.ts";
import { api } from "./data.ts";
import { onDay } from "./projects.tsx";
import { Stamp } from "./rounds.tsx";
import { coreOf } from "./summary-core.ts";
import { budgetQuery } from "./time.ts";

/** Under the project's own key, so whatever reloads the project reloads it too. */
export const summaryQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["project", org_id, project_id, "summary"],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/summary", {
          params: { path: { org_id, project_id }, query: { today: today() } },
        }),
      ),
  });

interface Props {
  org: string;
  view: ProjectView;
  nameOf: (id: string) => string;
}

export function Summary({ org, view, nameOf }: Props) {
  const { data: now } = useQuery(summaryQuery(org, view.id));
  const { data: budget } = useQuery({
    ...budgetQuery(org, view.id),
    enabled: view.actions.includes("can_view_budget"),
  });
  const { data: approvals = [] } = useQuery({
    ...approvalsQuery(org, view.id),
    enabled: view.client_id !== null,
  });
  if (!now) return null;
  const money = budget && standing(budget);
  const files = approvals.filter((a) => a.about === "file" && a.state === "asked");
  const waiting = now.waiting + files.length;
  const params = { org, project: view.id };
  const layers = coreOf({
    tasks: now.tasks,
    tasksDone: now.tasks_done,
    budgetPercent: money ? money.percent : null,
    hasClient: view.client_id !== null,
    approvals: approvals.map((a) => a.state),
  });
  const hasLists = now.milestones > 0 || now.late > 0 || waiting > 0;
  return (
    <section className="summary" aria-label="Where it stands">
      <div className="summary-hero">
        <div className="summary-core" aria-hidden="true">
          <Core size={260} layers={layers} settle="overview" />
        </div>
        <dl className="figures">
          <div data-layer="plan">
            <dt>
              <span className="layer-chip" data-layer="plan" aria-hidden="true" />
              Done
              <Help>Without cancelled tasks. Of a task with subtasks, only the subtasks count</Help>
            </dt>
            <dd>
              {now.tasks === 0 ? (
                <span className="figure-empty">No tasks yet</span>
              ) : (
                <>
                  <span className="figure-line">
                    <strong>{now.tasks_done}</strong>{" "}
                    <span className="figure-rest">
                      of {now.tasks} {now.tasks === 1 ? "task" : "tasks"}
                    </span>
                  </span>
                  <Progress
                    label="Tasks that are done"
                    value={(100 * now.tasks_done) / now.tasks}
                  />
                </>
              )}
            </dd>
          </div>
          {money && (
            <div data-layer="budget" data-bad={money.over || undefined}>
              <dt>
                <span className="layer-chip" data-layer="budget" aria-hidden="true" />
                Budget used
                <Help>Only leads and managers of the project see this</Help>
              </dt>
              <dd>
                <span className="figure-line">
                  <strong>{money.used}</strong> <span className="figure-rest">of {money.of}</span>
                </span>
                <Progress label="Budget used" value={money.percent} />
                {money.over && <p className="figure-over">Over by {money.left}</p>}
              </dd>
            </div>
          )}
          <div data-bad={now.late > 0 || undefined}>
            <dt>
              Late
              <Help>Tasks that were due before today and are not done</Help>
            </dt>
            <dd>
              <span className="figure-line">
                <strong>{now.late}</strong>{" "}
                <span className="figure-rest">{now.late === 1 ? "task" : "tasks"}</span>
              </span>
            </dd>
          </div>
          {view.client_id && (
            <div data-layer="approval">
              <dt>
                <span className="layer-chip" data-layer="approval" aria-hidden="true" />
                Waiting for the client
                <Help>Tasks where it is the client’s turn, and what they are asked to approve</Help>
              </dt>
              <dd>
                <span className="figure-line">
                  <strong>{waiting}</strong>{" "}
                  <span className="figure-rest">{waiting === 1 ? "thing" : "things"}</span>
                </span>
              </dd>
            </div>
          )}
        </dl>
      </div>
      {hasLists && (
        <div className="summary-lists">
          {now.milestones > 0 && (
            <Few
              title={`Milestones, ${now.milestones_done} of ${now.milestones} reached`}
              more={now.milestones - now.milestone_items.length}
            >
              {now.milestone_items.map((t) => (
                <Line key={t.id} {...params} task={t}>
                  {t.approval && !t.done && <Stamp standing={t.approval} reader="team" />}
                  <Due task={t} />
                </Line>
              ))}
            </Few>
          )}
          {now.late > 0 && (
            <Few title="Late" more={now.late - now.late_items.length}>
              {now.late_items.map((t) => (
                <Line key={t.id} {...params} task={t} who={t.owner_id ? nameOf(t.owner_id) : null}>
                  <Due task={t} />
                </Line>
              ))}
            </Few>
          )}
          {waiting > 0 && (
            <Few title="Waiting for the client" more={now.waiting - now.waiting_items.length}>
              {now.waiting_items.map((t) => (
                <Line key={t.id} {...params} task={t}>
                  <Due task={t} />
                </Line>
              ))}
              {files.map((a) => (
                <li key={a.id}>
                  <Link to="/o/$org/p/$project/client" params={params}>
                    {a.rounds[0]?.title}
                  </Link>
                  <span className="summary-due">To approve</span>
                </li>
              ))}
            </Few>
          )}
        </div>
      )}
    </section>
  );
}

const Due = ({ task: t }: { task: Part }) => (
  <span className="summary-due" data-late={t.late || undefined}>
    {t.done && "Reached"}
    {!t.done && t.late && "Late, "}
    {!t.done && (t.due_on ? onDay(t.due_on) : "No date")}
  </span>
);

function Few({ title, more, children }: { title: string; more: number; children: ReactNode }) {
  return (
    <section className="summary-pane" aria-label={title}>
      <h2>{title}</h2>
      <ul className="lines">{children}</ul>
      {more > 0 && <p className="quiet">and {more} more</p>}
    </section>
  );
}

interface LineProps {
  org: string;
  project: string;
  task: Part;
  who?: string | null;
  children: ReactNode;
}

const Line = ({ org, project, task, who, children }: LineProps) => (
  <li>
    <div>
      <Link to="/o/$org/p/$project" params={{ org, project }} search={{ task: task.id }}>
        {task.title}
      </Link>
      {who !== undefined && <span className="quiet under">{who ?? "Nobody owns it"}</span>}
    </div>
    <span className="summary-end">{children}</span>
  </li>
);
