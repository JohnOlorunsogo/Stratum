/** Everything the organization has, to take along. */
import { data, type WholeExport } from "@stratum/api-client";
import { Button } from "@stratum/ui";
import { hasScene, Scene } from "@stratum/ui/art";
import { queryOptions, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "./action.ts";
import { api, queries } from "./data.ts";
import { saySize } from "./file-words.ts";
import { Problem, Section, Sure, when } from "./parts.tsx";
import { surely } from "./prove.tsx";

const under = (e: WholeExport) => e.state === "waiting" || e.state === "making";

const exportsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["exports", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/exports", { params: { path: { org_id } } })),
    refetchInterval: ({ state }) => (state.data?.some(under) ? 5_000 : 60_000),
  });

export function WholeExports({ org }: { org: string }) {
  const { data: found } = useQuery(exportsQuery(org));
  const [asking, setAsking] = useState(false);
  const reload = () => queries.invalidateQueries({ queryKey: ["exports", org] });
  const shown = found?.filter((e) => e.state !== "gone") ?? [];
  const readyArt = shown.some((e) => e.state === "ready") && hasScene("export-ready");
  return (
    <Section
      title="Export everything"
      about="A ZIP with all tables as JSON and CSV, all files, and a description of the format. It can be fetched for 7 days."
      solid={readyArt}
    >
      {readyArt && (
        <div className="spot-art" aria-hidden="true">
          <Scene name="export-ready" />
        </div>
      )}
      {!found && <p role="status">Loading</p>}
      {shown.length > 0 && (
        <ul className="lines" aria-label="Exports">
          {shown.map((e) => (
            <Line key={e.id} org={org} made={e} reload={reload} />
          ))}
        </ul>
      )}
      <Button
        isDisabled={!found || shown.some(under)}
        tip="Made in the background. You get an email when it is ready"
        onPress={() => setAsking(true)}
      >
        Export everything
      </Button>
      <Sure
        title="Export everything?"
        button="Export"
        isOpen={asking}
        onClose={() => setAsking(false)}
        onSure={async () => {
          try {
            await surely(() =>
              api.POST("/v1/orgs/{org_id}/exports", { params: { path: { org_id: org } } }),
            );
          } finally {
            await reload();
          }
        }}
      >
        <p>
          It has everything: all private projects, hours, rates and the audit log too. Whoever has
          the file can read all of it. The owners get an email about it, and you get one when it is
          ready.
        </p>
      </Sure>
    </Section>
  );
}

const SAYS: Partial<Record<WholeExport["state"], string>> = {
  waiting: "Starts in a moment",
  making: "Being made. You can leave this page",
  failed: "Did not work. Ask for a new one",
};

function Line({ org, made, reload }: { org: string; made: WholeExport; reload: () => unknown }) {
  const { busy, problem, run } = useAction();
  const [going, setGoing] = useState(false);
  const path = { org_id: org, export_id: made.id };
  const fetchIt = async () => {
    try {
      const { url } = await surely(() =>
        data(api.POST("/v1/orgs/{org_id}/exports/{export_id}/link", { params: { path } })),
      );
      // It answers with a file to save, so this page stays
      location.assign(url);
    } finally {
      await reload();
    }
  };
  return (
    <li>
      <div>
        <p>
          {when(made.asked_at)}
          {made.asked_by_name && ` by ${made.asked_by_name}`}
        </p>
        <p className="quiet" role="status">
          {made.state === "ready" && made.expires_at ? (
            <>
              {saySize(made.size ?? 0)}, until {when(made.expires_at)}
            </>
          ) : (
            SAYS[made.state]
          )}
        </p>
        <Problem>{problem}</Problem>
      </div>
      <div className="row">
        {made.state === "ready" && (
          <Button
            isDisabled={busy}
            tip="The audit log records who downloaded it"
            onPress={() => void run(fetchIt)}
          >
            Download
          </Button>
        )}
        <Button kind="quiet" onPress={() => setGoing(true)}>
          {made.state === "ready" || made.state === "failed" ? "Remove" : "Stop"}
        </Button>
      </div>
      <Sure
        title="Remove this export?"
        button="Remove"
        isOpen={going}
        onClose={() => setGoing(false)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/exports/{export_id}", { params: { path } });
          await reload();
        }}
      >
        <p>Nobody can fetch it after that. You can ask for a new one.</p>
      </Sure>
    </li>
  );
}
