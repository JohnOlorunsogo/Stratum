import { useQuery } from "@tanstack/react-query";
import { healthQuery, type Status } from "./data.ts";
import { Page, Section, when } from "./parts.tsx";
import { STATUS } from "./words.tsx";

export function Health() {
  const { data: seen, error } = useQuery(healthQuery);
  if (!seen) {
    return (
      <Page title="System">
        {error ? <p role="alert">The server did not answer.</p> : <p role="status">Loading</p>}
      </Page>
    );
  }
  const troubled = seen.jobs.filter((j) => j.failed_at || j.silent);
  const stuck = seen.readers.filter((r) => r.held > 0);
  return (
    <Page
      title="System"
      mark={
        <span className="status" data-status={seen.good ? "active" : "suspended"} role="status">
          {seen.good ? "All is well" : "Something needs a look"}
        </span>
      }
    >
      <Section title="Work in the background">
        {seen.jobs.length === 0 && <p>It has not started since the last update.</p>}
        {seen.jobs.length > 0 && troubled.length === 0 && (
          <p>All {seen.jobs.length} parts did their work.</p>
        )}
        {troubled.length > 0 && (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Part</th>
                <th scope="col">What is wrong</th>
                <th scope="col">Worked last</th>
              </tr>
            </thead>
            <tbody>
              {troubled.map((j) => (
                <tr key={j.name}>
                  <td>{j.name}</td>
                  <td>
                    {j.failed_at ? (
                      <>
                        Fails since {when(j.failed_at)} <span className="code">{j.error}</span>
                      </>
                    ) : (
                      "Says nothing"
                    )}
                  </td>
                  <td>{j.ran_at ? when(j.ran_at) : "Never"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>
      <Section title="Events">
        <p>
          {stuck.length === 0
            ? "None is stuck."
            : "These could not be handled. They are tried again every five minutes."}
        </p>
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Reader</th>
              <th scope="col" className="number">
                Waiting
              </th>
              <th scope="col" className="number">
                Stuck
              </th>
            </tr>
          </thead>
          <tbody>
            {seen.readers.map((r) => (
              <tr key={r.name}>
                <td className="code">{r.name}</td>
                <td className="number">{r.behind}</td>
                <td className="number">{r.held}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>
      <Section title="Audit logs">
        {seen.audit ? (
          <p>
            {seen.audit.broken
              ? `${seen.audit.broken} organizations have a log that was altered.`
              : `Intact, all ${seen.audit.records.toLocaleString()} records.`}{" "}
            Checked {when(seen.audit.checked_at)}.
          </p>
        ) : (
          <p>Not checked yet.</p>
        )}
      </Section>
      <Section title="Organizations">
        <dl className="facts">
          {(Object.keys(STATUS) as Status[]).map((s) => (
            <div key={s}>
              <dt>{STATUS[s]}</dt>
              <dd>{(seen.counts[s] ?? 0).toLocaleString()}</dd>
            </div>
          ))}
        </dl>
      </Section>
    </Page>
  );
}
