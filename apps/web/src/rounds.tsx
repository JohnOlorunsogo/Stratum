/** The revision block of something that needs approval: every time it was asked, and the answer. */
import type { Reader, Round, Standing } from "@stratum/shared/client-words";
import { sayStanding } from "@stratum/shared/client-words";
import { when } from "./parts.tsx";
import { onDay } from "./projects.tsx";

/** Like a stamp on a drawing. Its edge differs for each, and the words always say it. */
export const Stamp = ({ standing, reader }: { standing: Standing | null; reader: Reader }) => (
  <span className="stamp" data-standing={standing ?? "withdrawn"}>
    {sayStanding(standing, reader)}
  </span>
);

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
            <th scope="row" className="code">
              {r.version ?? r.number}
            </th>
            <td>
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
            <td>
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
