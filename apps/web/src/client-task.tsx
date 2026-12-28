/** What the client sees of a task, and what is asked of them about it. */
import type { ProjectView, Task } from "@stratum/api-client";
import { Area, Button, Check, Tip } from "@stratum/ui";
import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { AskApproval } from "./ask-approval.tsx";
import { Stamp } from "./rounds.tsx";
import type { Save } from "./task-inputs.tsx";

interface Props {
  org: string;
  view: ProjectView;
  task: Task;
  save: Save;
}

export function ClientTask({ org, view, task, save }: Props) {
  const [asking, setAsking] = useState(false);
  const may = view.actions.includes("can_share_with_client");
  // Work of our own has no client
  if (!view.client_id) return null;
  if (!may && !task.client_visible && !task.needs_approval) return null;
  const change = (values: Parameters<Save>[1]) => void save(task, values);
  return (
    <section className="panel-part" aria-label="Client">
      <h3 className="panel-label">Client</h3>
      <Check
        help="Goes for every client on this project. Hiding it takes back an open question"
        isSelected={task.client_visible}
        isDisabled={!may}
        onChange={(client_visible) => change({ client_visible })}
      >
        The client sees this task
      </Check>
      <p className="panel-note">
        {task.client_visible
          ? "They see its title, its dates, whether it is done, and the note below. Nothing else."
          : "Only your team knows of it."}
      </p>
      {task.client_visible && (
        <>
          <Note key={task.id} task={task} save={save} isDisabled={!may} />
          <Check
            help="They are notified, and find it first on their page, under Waiting for you"
            isSelected={task.waits_for_client}
            isDisabled={!may}
            onChange={(waits_for_client) => change({ waits_for_client })}
          >
            It is the client’s turn
          </Check>
        </>
      )}
      {task.milestone && (
        <Check
          help="The milestone cannot get a done status until the client has approved it"
          isSelected={task.needs_approval}
          isDisabled={!may}
          onChange={(needs_approval) => change({ needs_approval })}
        >
          Not done before the client approves it
        </Check>
      )}
      {task.milestone && (task.approval || may) && (
        <div className="row standing-row">
          {task.approval && (
            <Tip text="Shows every question and answer so far, under Client">
              <Link
                to="/o/$org/p/$project/client"
                params={{ org, project: view.id }}
                className="stamp-link"
              >
                <Stamp standing={task.approval} reader="team" />
              </Link>
            </Tip>
          )}
          {may && task.approval !== "asked" && (
            <Button
              tip="You can add a note first. Nothing is sent before you confirm"
              onPress={() => setAsking(true)}
            >
              {task.approval ? "Ask again" : "Ask for approval"}
            </Button>
          )}
        </div>
      )}
      {task.milestone && task.approval === "asked" && (
        <p className="panel-note">
          Changing its name or due date takes the question back, so ask again after that.
        </p>
      )}
      <AskApproval
        org={org}
        project={view.id}
        what={{ task_id: task.id }}
        name={task.title}
        isOpen={asking}
        onClose={() => setAsking(false)}
      />
    </section>
  );
}

interface NoteProps {
  task: Task;
  save: Save;
  isDisabled: boolean;
}

/** Words that are only for the client. Saved on leaving the box. */
function Note({ task, save, isDisabled }: NoteProps) {
  const now = task.client_note ?? "";
  const [typed, setTyped] = useState(now);
  // The task as it was when typing began. Saving against a newer one would hide a conflict
  const base = useRef<Task | null>(null);
  useEffect(() => {
    if (!base.current) setTyped(now);
  }, [now]);
  return (
    <Area
      label="Note to the client"
      help="Every client on the project can read it. Saved when you leave the box"
      value={typed}
      rows={3}
      maxLength={2000}
      isDisabled={isDisabled}
      onChange={(v) => {
        base.current ??= task;
        setTyped(v);
      }}
      onCommit={() => {
        const from = base.current;
        base.current = null;
        const client_note = typed.trim() || null;
        if (from && client_note !== from.client_note) void save(from, { client_note });
      }}
    />
  );
}
