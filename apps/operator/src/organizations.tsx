import { Pick, SearchInput } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useDeferredValue, useState } from "react";
import { findQuery, type Status } from "./data.ts";
import { Page, when } from "./parts.tsx";
import { PLANS, STATUS, StatusWord } from "./words.tsx";

export function Organizations() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<Status | "all">("all");
  const { data: found, error } = useQuery(findQuery(useDeferredValue(q), status));
  return (
    <Page title="Organizations">
      <div className="finding">
        <SearchInput
          label="Name, domain, id or an owner’s email"
          value={q}
          onChange={setQ}
          maxLength={200}
        />
        <Pick
          label="Status"
          value={status}
          choices={[
            { id: "all" as const, text: "All" },
            ...(Object.keys(STATUS) as Status[]).map((id) => ({ id, text: STATUS[id] })),
          ]}
          onChange={setStatus}
        />
      </div>
      {error && (
        <p role="alert">The list could not be loaded. It is tried again when you search.</p>
      )}
      {!found && !error && <p role="status">Loading</p>}
      {found?.length === 0 && <p role="status">Nothing matches</p>}
      {found && found.length > 0 && (
        <div className="wide" tabIndex={-1}>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Status</th>
                <th scope="col">Plan</th>
                <th scope="col" className="number">
                  People
                </th>
                <th scope="col">Since</th>
              </tr>
            </thead>
            <tbody>
              {found.map((o) => (
                <tr key={o.id}>
                  <td>
                    <Link to="/organizations/$org" params={{ org: o.id }}>
                      {o.name}
                    </Link>
                  </td>
                  <td>
                    <StatusWord status={o.status} />
                  </td>
                  <td>{PLANS[o.plan]}</td>
                  <td className="number">{o.people}</td>
                  <td>{when(o.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {found?.length === 50 && <p className="quiet">The first 50. Search to narrow it down.</p>}
    </Page>
  );
}
