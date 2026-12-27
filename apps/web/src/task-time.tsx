/** Time worked on one task, against what was estimated. */
import type { ProjectView, Task } from "@stratum/api-client";
import { day } from "@stratum/shared/day";
import { sayDuration } from "@stratum/shared/duration";
import { Button } from "@stratum/ui";
import { useInfiniteQuery } from "@tanstack/react-query";
import { taskTimeQuery } from "./time.ts";
import { LogTime } from "./time-form.tsx";
import { sayTime, TimeLines, total } from "./time-lines.tsx";

interface Props {
  org: string;
  view: ProjectView;
  task: Task;
  me: string;
}

export function TaskTime({ org, view, task, me }: Props) {
  const list = useInfiniteQuery(taskTimeQuery(org, task.id));
  const everyone = view.actions.includes("can_view_budget");
  if (list.isError && !list.data) return <p role="alert">The time could not be loaded.</p>;
  if (!list.data) return <p role="status">Loading the time</p>;
  const entries = list.data.pages.flatMap((p) => p.items);
  return (
    <div className="stack">
      <p>
        <strong>
          {sayTime(total(entries))}
          {list.hasNextPage && " or more"}
        </strong>{" "}
        {everyone ? "worked by everyone" : "worked by you"}
        {task.estimate_secs !== null && ` of ${sayDuration(task.estimate_secs)} estimated`}
      </p>
      {view.actions.includes("can_log_time") && !view.archived_at && (
        <LogTime org={org} on={{ project_id: view.id, task_id: task.id }} />
      )}
      {entries.length > 0 && (
        <TimeLines
          org={org}
          me={me}
          entries={entries}
          label="Time on this task"
          named={everyone}
          about={false}
          approves={view.actions.includes("can_approve_time")}
          dated={(d) => day.format(new Date(d))}
        />
      )}
      {list.hasNextPage && (
        <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
          Show older
        </Button>
      )}
    </div>
  );
}
