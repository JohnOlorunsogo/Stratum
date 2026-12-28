/** Time entries as lines, wherever they are listed. */
import type { EntryView } from "@stratum/api-client";
import { sayDuration } from "@stratum/shared/duration";
import { Button, Dialog } from "@stratum/ui";
import { useState } from "react";
import { ChangeTime, CorrectTime, RemoveTime } from "./time-form.tsx";

/** Less than nothing takes away time that was approved before. */
export const sayTime = (secs: number) => (secs < 0 ? `−${sayDuration(-secs)}` : sayDuration(secs));

export const total = (entries: { seconds: number }[]) =>
  entries.reduce((sum, e) => sum + e.seconds, 0);

const STATES = { open: "Not submitted", submitted: "Waiting for approval", approved: "Approved" };

export function subjectOf(e: EntryView): { code: string; text: string } {
  if (!e.project) return { code: "", text: "A project you can no longer open" };
  if (e.task) return { code: `${e.project.code}-${e.task.number}`, text: e.task.title };
  return { code: e.project.code, text: e.project.name };
}

interface LinesProps {
  org: string;
  me: string;
  entries: EntryView[];
  label: string;
  /** Who worked it, where there can be several. */
  named?: boolean;
  /** What it was for, unless the screen is about just that. */
  about?: boolean;
  /** Leads and managers can correct what they approved. */
  approves?: boolean;
  /** Which part of the line says when. */
  dated?: (day: string) => React.ReactNode;
}

export function TimeLines(props: LinesProps) {
  const { org, me, entries, label, named, about = true, approves, dated } = props;
  const [open, setOpen] = useState<{
    entry: EntryView;
    how: "change" | "correct" | "remove";
  } | null>(null);
  const close = () => setOpen(null);
  return (
    <>
      <ul className="time-lines" aria-label={label}>
        {entries.map((e) => {
          const { code, text } = subjectOf(e);
          const mine = e.user_id === me;
          const words = `${sayTime(e.seconds)}, ${text}`;
          return (
            <li key={e.id}>
              <span className="time-long code">{sayTime(e.seconds)}</span>
              <div className="time-what">
                {about && (
                  <p>
                    {code && <span className="code">{code}</span>}{" "}
                    <span className="title">{text}</span>
                  </p>
                )}
                {named && <p className={about ? "quiet" : "title"}>{e.person}</p>}
                {e.note && <p className="said">{e.note}</p>}
                <p className="quiet">
                  {dated && <>{dated(e.worked_on)}. </>}
                  {STATES[e.state]}
                  {!e.billable && ", not billable"}
                  {e.corrects_id && ", correction"}
                </p>
              </div>
              {mine && e.state === "open" && !e.corrects_id && e.project && (
                <Button
                  kind="quiet"
                  aria-label={`Change ${words}`}
                  onPress={() => setOpen({ entry: e, how: "change" })}
                >
                  Change
                </Button>
              )}
              {e.corrects_id && e.created_by === me && e.state === "open" && (
                <Button
                  kind="quiet"
                  aria-label={`Delete the correction ${words}`}
                  onPress={() => setOpen({ entry: e, how: "remove" })}
                >
                  Delete
                </Button>
              )}
              {(mine || approves) && e.state === "approved" && !e.corrects_id && e.project && (
                <Button
                  kind="quiet"
                  aria-label={`Correct ${words}`}
                  tip="Approved time stays. The difference is added beside it, for approval"
                  onPress={() => setOpen({ entry: e, how: "correct" })}
                >
                  Correct
                </Button>
              )}
            </li>
          );
        })}
      </ul>
      <Dialog title="Change time" isOpen={open?.how === "change"} onClose={close}>
        {open && <ChangeTime org={org} entry={open.entry} onDone={close} />}
      </Dialog>
      <RemoveTime org={org} entry={open?.how === "remove" ? open.entry : null} onClose={close} />
      <Dialog title="Correct approved time" isOpen={open?.how === "correct"} onClose={close}>
        {open && <CorrectTime org={org} entry={open.entry} onDone={close} />}
      </Dialog>
    </>
  );
}
