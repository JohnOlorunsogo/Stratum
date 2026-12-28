/** The revision block of something that needs approval: every time it was asked, and the answer. */
import type { Reader, Round, Standing } from "@stratum/shared/client-words";
import { sayStanding } from "@stratum/shared/client-words";
import { useEffect, useRef, useState } from "react";
import { when } from "./parts.tsx";
import { onDay } from "./projects.tsx";

/** Like a stamp on a drawing. Its edge differs for each, and the words always say it. */
export function Stamp({ standing, reader }: { standing: Standing | null; reader: Reader }) {
  const prev = useRef(standing);
  const [stamped, setStamped] = useState(false);
  useEffect(() => {
    if (prev.current !== "approved" && standing === "approved") setStamped(true);
    prev.current = standing;
  }, [standing]);
  return (
    <span
      className="stamp"
      data-standing={standing ?? "withdrawn"}
      data-stamped={stamped ? "" : undefined}
      onAnimationEnd={() => setStamped(false)}
    >
      {sayStanding(standing, reader)}
    </span>
  );
}

interface RoundsProps {
  /** What it is about, for those who hear the table. */
  about: string;
  rounds: Round[];
  reader: Reader;
}

export function Rounds({ about, rounds, reader }: RoundsProps) {
  const versions = rounds.some((r) => r.version !== null);
  return (
    <table className="rounds" aria-label={`Approval of ${about}`}>
      <thead>
        <tr>
          <th scope="col">{versions ? "Version" : "Round"}</th>
          <th scope="col">Asked</th>
          <th scope="col">Answer</th>
        </tr>
      </thead>
      <tbody>
        {rounds.map((r) => (
          <tr key={r.number}>
            <th scope="row" className="code" data-head={versions ? "Version" : "Round"}>
              {r.version ?? r.number}
            </th>
            <td data-head="Asked">
              {/* A milestone has no versions: its name and date are what was asked about */}
              {r.version === null && (
                <p>
                  {r.title}
                  {r.due_on && <>, due {onDay(r.due_on)}</>}
                </p>
              )}
              <p>
                {r.asker || "Someone"}, {when(r.asked_at)}
              </p>
              {r.note && <p className="said">{r.note}</p>}
              {r.wanted_by && <p className="quiet">Answer wanted by {onDay(r.wanted_by)}</p>}
            </td>
            <td data-head="Answer">
              <Stamp standing={r.standing} reader={reader} />
              {r.decided_at && (
                <p>
                  {r.decider || "Someone"}, {when(r.decided_at)}
                </p>
              )}
              {r.reason && <p className="said">{r.reason}</p>}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
