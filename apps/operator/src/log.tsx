/** What operators did. */
import { data } from "@stratum/api-client";
import type { Done } from "@stratum/api-client/console";
import { Button } from "@stratum/ui";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { api } from "./data.ts";
import { Page, when } from "./parts.tsx";
import { did } from "./words.tsx";

const AT_ONCE = 50;

export function Log() {
  const log = useInfiniteQuery({
    queryKey: ["log"],
    queryFn: ({ pageParam }) =>
      data(api.GET("/api/log", { params: { query: pageParam ? { before: pageParam } : {} } })),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.length < AT_ONCE ? null : last.at(-1)?.id),
  });
  const lines = log.data?.pages.flat();
  return (
    <Page title="Log">
      <p className="quiet">Nobody can change or remove a line, whoever they are.</p>
      {log.error && (
        <div className="pane">
          <p role="alert">The log could not be loaded.</p>
        </div>
      )}
      {!lines && !log.error && (
        <div className="pane">
          <p role="status">Loading</p>
        </div>
      )}
      {lines && (
        <div className="pane stack">
          <Lines lines={lines} named />
          {log.hasNextPage && (
            <Button isDisabled={log.isFetchingNextPage} onPress={() => void log.fetchNextPage()}>
              Show older
            </Button>
          )}
        </div>
      )}
    </Page>
  );
}

/** `named`: with the organization each is about. */
export function Lines({ lines, named = false }: { lines: Done[]; named?: boolean }) {
  if (lines.length === 0) return <p className="quiet">Nothing yet</p>;
  return (
    <div className="wide" tabIndex={-1}>
      <table className="table">
        <thead>
          <tr>
            <th scope="col">When</th>
            <th scope="col">Who</th>
            <th scope="col">What</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((l) => (
            <tr key={l.id}>
              <td className="col-when">{when(l.at)}</td>
              <td>{l.by ?? "By command"}</td>
              <td>
                {did(l)}
                {typeof l.detail.who === "string" && `: ${l.detail.who}`}
                {typeof l.detail.table === "string" && `: ${l.detail.table}`}
                {named && l.about_org && (
                  <>
                    {" "}
                    <Link to="/organizations/$org" params={{ org: l.about_org }}>
                      {l.about_name ?? l.about_org}
                    </Link>
                  </>
                )}
                {l.reason && <span className="quiet under">{l.reason}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
