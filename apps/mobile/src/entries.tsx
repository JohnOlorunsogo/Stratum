/** Time entries as lines, wherever they are listed. */
import type { EntryView } from "@stratum/api-client";
import { sayDuration } from "@stratum/shared/duration";
import { Line, Note, Sheet, Words } from "./ui.tsx";

/** Less than nothing takes away time that was approved before. */
export const sayTime = (secs: number) => (secs < 0 ? `−${sayDuration(-secs)}` : sayDuration(secs));
export const total = (entries: { seconds: number }[]) =>
  entries.reduce((sum, e) => sum + e.seconds, 0);

const STATES = { open: "Not submitted", submitted: "Waiting for approval", approved: "Approved" };

export function aboutOf(e: EntryView): string {
  if (!e.project) return "A project you can no longer open";
  return e.task
    ? `${e.project.code}-${e.task.number} ${e.task.title}`
    : `${e.project.code} ${e.project.name}`;
}

interface EntriesProps {
  entries: EntryView[];
  /** For those that can still be changed. */
  onOpen?: (entry: EntryView) => void;
  dated?: (day: string) => string;
}

export const Entries = ({ entries, onOpen, dated }: EntriesProps) => (
  <Sheet>
    {entries.map((e, i) => (
      <Line
        key={e.id}
        first={i === 0}
        {...(onOpen && e.state === "open" && e.project
          ? { onPress: () => onOpen(e), accessibilityHint: "Change or remove it" }
          : {})}
      >
        <Words>
          <Words strong>{sayTime(e.seconds)}</Words> {aboutOf(e)}
        </Words>
        <Note>
          {[
            dated?.(e.worked_on),
            STATES[e.state],
            e.billable ? null : "Not billable",
            e.corrects_id && "Correction",
          ]
            .filter(Boolean)
            .join(". ")}
        </Note>
        {e.note && <Words tone="graphite2">{e.note}</Words>}
      </Line>
    ))}
  </Sheet>
);
