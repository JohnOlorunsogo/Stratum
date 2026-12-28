/** What a customer has in here, for as long as one of its owners allows it. */
import { data } from "@stratum/api-client";
import type { Detail, Seen } from "@stratum/api-client/console";
import { Area, Button, Pick } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, organizationQuery, queries, tablesQuery } from "./data.ts";
import { Because, Problem, Section, SHORTEST, useAction, when } from "./parts.tsx";

export function Content({ org }: { org: Detail }) {
  const [asking, setAsking] = useState(false);
  const params = { path: { org_id: org.id } };
  if (org.access) return <Looking org={org} until={org.access.ends_at} />;
  return (
    <Section title="Content">
      <p>You cannot see what is in it. An owner has to allow that, for a day at most.</p>
      <Button
        isDisabled={org.status !== "active"}
        tip="Emails them what you write, with a link to where they can allow it"
        onPress={() => setAsking(true)}
      >
        Ask its owners
      </Button>
      <Because
        title="Ask to look at content?"
        button="Send"
        tell="They get this in an email, with a link to where they can allow it"
        isOpen={asking}
        onClose={() => setAsking(false)}
        onSure={async (reason, tell) => {
          await api.POST("/api/organizations/{org_id}/ask", { params, body: { reason, tell } });
          await queries.invalidateQueries({ queryKey: ["organization", org.id] });
        }}
      />
    </Section>
  );
}

interface Shown extends Seen {
  table: string;
  reason: string;
}

function Looking({ org, until }: { org: Detail; until: string }) {
  const { data: tables = [] } = useQuery(tablesQuery(org.id));
  const [table, setTable] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [seen, setSeen] = useState<Shown | null>(null);
  const { busy, problem, run } = useAction();
  const about = tables.find((t) => t.name === table)?.about;
  async function look(body: { table: string; reason: string; after?: string[] | null }) {
    const params = { path: { org_id: org.id } };
    try {
      return await data(api.POST("/api/organizations/{org_id}/look", { params, body }));
    } catch (e) {
      // Perhaps an owner ended it. Then this goes from the screen as well
      await queries.invalidateQueries(organizationQuery(org.id));
      throw e;
    }
  }
  return (
    <Section title="Content">
      <p>
        An owner allows you to look until {when(until)}. Each look is on their own audit log, before
        you see anything.
      </p>
      <div className="stack">
        <Pick
          label="What to look at"
          value={table}
          choices={tables.map((t) => ({ id: t.name, text: t.name.replaceAll("_", " ") }))}
          onChange={setTable}
          // An empty list does not open, and the press would be lost
          isDisabled={tables.length === 0}
        />
        {about && <p className="quiet">{about}</p>}
        <Area
          label="Reason"
          help="For our own log. The customer does not see it"
          value={reason}
          onChange={setReason}
          maxLength={500}
          rows={2}
        />
      </div>
      <Problem>{problem}</Problem>
      <Button
        tip="Their audit log records it before you see anything"
        isDisabled={busy || !table || reason.trim().length < SHORTEST}
        onPress={() =>
          table &&
          void run(async () => setSeen({ ...(await look({ table, reason })), table, reason }))
        }
      >
        Look
      </Button>
      {seen && (
        <>
          <Rows seen={seen} />
          {seen.after && (
            <Button
              isDisabled={busy}
              onPress={() =>
                void run(async () => {
                  const { table, reason, after } = seen;
                  const more = await look({ table, reason, after });
                  setSeen({ ...seen, rows: [...seen.rows, ...more.rows], after: more.after });
                })
              }
            >
              Show more
            </Button>
          )}
        </>
      )}
    </Section>
  );
}

function Rows({ seen }: { seen: Shown }) {
  if (seen.rows.length === 0) return <p role="status">It has none of these</p>;
  const name = seen.table.replaceAll("_", " ");
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: it scrolls, so the keyboard has to reach it
    <section className="wide content" aria-label={name} tabIndex={0}>
      <table className="table">
        <thead>
          <tr>
            {seen.columns.map((c) => (
              <th scope="col" key={c}>
                {c.replaceAll("_", " ")}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {seen.rows.map((row) => (
            <tr key={row.join("|")}>
              {row.map((value, i) => (
                <td key={seen.columns[i]}>{value}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
