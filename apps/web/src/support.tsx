/** Letting our support look at what is here. An owner opens the door, and it closes by itself. */
import { data } from "@stratum/api-client";
import { Button, Dialog, Pick } from "@stratum/ui";
import { queryOptions, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "./action.ts";
import { api, meQuery, queries } from "./data.ts";
import { Problem, Section, when } from "./parts.tsx";
import { surely } from "./prove.tsx";

const supportQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["support", org_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/support-access", { params: { path: { org_id } } })),
    refetchInterval: 60_000,
  });

const HOURS = [
  { id: "1", text: "1 hour" },
  { id: "4", text: "4 hours" },
  { id: "24", text: "24 hours" },
];

export function SupportAccess({ org }: { org: { id: string } }) {
  const params = { path: { org_id: org.id } };
  const { data: now, isSuccess } = useQuery(supportQuery(org.id));
  const { data: me } = useQuery(meQuery);
  const owner = me?.organizations.find((o) => o.id === org.id)?.role === "owner";
  const [asking, setAsking] = useState(false);
  const [hours, setHours] = useState("4");
  const { busy, problem, run } = useAction();
  const reload = () => queries.invalidateQueries({ queryKey: ["support", org.id] });
  return (
    <Section
      title="Help from support"
      about="Our support cannot see what is in here unless an owner allows it, for a day at most. The audit log shows each time they looked."
    >
      {!isSuccess && <p role="status">Loading</p>}
      {isSuccess && (
        <p role="status">
          {now ? (
            <>
              Support may look until {when(now.ends_at)}
              {now.allowed_by_name && `, allowed by ${now.allowed_by_name}`}.
            </>
          ) : (
            "Support cannot look."
          )}
        </p>
      )}
      <Problem>{problem}</Problem>
      {now && (
        <Button
          isDisabled={busy}
          tip="From then on they see nothing more"
          onPress={() =>
            void run(async () => {
              await api.DELETE("/v1/orgs/{org_id}/support-access", { params });
              await reload();
            })
          }
        >
          End it now
        </Button>
      )}
      {isSuccess && !now && (
        <Button
          isDisabled={!owner}
          tip="You choose for how long first. They can change nothing"
          onPress={() => setAsking(true)}
        >
          Let support look
        </Button>
      )}
      {isSuccess && !now && !owner && <p className="quiet">Only an owner can allow it.</p>}
      <Dialog title="Let support look?" isOpen={asking} onClose={() => setAsking(false)}>
        <p>
          They can read everything in here, private projects too, and change nothing. They do not
          see files, only their names. All owners get an email.
        </p>
        <Pick
          label="For how long"
          help="It ends by itself. An owner or administrator can end it sooner"
          value={hours}
          choices={HOURS}
          onChange={setHours}
        />
        <Problem>{problem}</Problem>
        <div className="row">
          <Button
            kind="primary"
            isDisabled={busy}
            onPress={() =>
              void run(async () => {
                await surely(() =>
                  api.POST("/v1/orgs/{org_id}/support-access", {
                    params,
                    body: { hours: Number(hours) },
                  }),
                );
                await reload();
                setAsking(false);
              })
            }
          >
            Allow
          </Button>
          <Button kind="quiet" onPress={() => setAsking(false)}>
            Cancel
          </Button>
        </div>
      </Dialog>
    </Section>
  );
}
