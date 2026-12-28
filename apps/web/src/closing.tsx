/** An owner closes the organization, and can take that back until everything is deleted. */
import { data, type Organization } from "@stratum/api-client";
import { Button, Field } from "@stratum/ui";
import { useSuspenseQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useState } from "react";
import { useAction } from "./action.ts";
import { api, meQuery, queries } from "./data.ts";
import { WholeExports } from "./exports.tsx";
import { StillPaying } from "./our-plan.tsx";
import { Plate, Problem, Section, Sure } from "./parts.tsx";
import { sayDay } from "./plan-words.ts";
import { surely } from "./prove.tsx";

export function CloseIt({ org }: { org: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  const router = useRouter();
  const [asking, setAsking] = useState(false);
  const [name, setName] = useState("");
  const here = me.organizations.find((o) => o.id === org);
  if (here?.role !== "owner") return null;
  return (
    <Section
      title="Close the organization"
      about="Nobody can open it any more, and 30 days later everything in it is deleted."
    >
      <Button
        tip="Says what happens and asks for its name first. An owner can take it back for 30 days"
        onPress={() => {
          setName("");
          setAsking(true);
        }}
      >
        Close {here.name}
      </Button>
      <Sure
        title={`Close ${here.name}?`}
        button="Close it"
        isOpen={asking}
        onClose={() => setAsking(false)}
        onSure={async () => {
          await surely(() =>
            data(
              api.POST("/v1/orgs/{org_id}/closing", {
                params: { path: { org_id: org } },
                body: { name },
              }),
            ),
          );
          await queries.invalidateQueries({ queryKey: ["me"] });
          await router.invalidate();
        }}
      >
        <p>
          All members and clients lose access at once. For 30 days any owner can take this back, or
          export everything. After that the projects, tasks, files, hours and settings are deleted,
          and nobody can bring them back.
        </p>
        <p>A subscription is cancelled now. What is paid is not refunded.</p>
        <Field
          label="Type its name to go on"
          value={name}
          onChange={setName}
          autoComplete="off"
          isRequired
        />
      </Sure>
    </Section>
  );
}

/** Instead of the organization, while it waits to be deleted. */
export function BeingClosed({ org, onOpen }: { org: Organization; onOpen: () => Promise<void> }) {
  const { busy, problem, run } = useAction();
  const day = org.closes_at ? sayDay(org.closes_at) : "soon";
  const owns = org.role === "owner";
  return (
    <Plate title={`${org.name} was closed`} scene="plan-ended">
      <p>
        {owns
          ? `An owner closed it. On ${day} everything in it is deleted. Until then you can take that back.`
          : "One of its owners closed it. Ask them if you still need something from it."}
      </p>
      {owns && (
        <>
          <Problem>{problem}</Problem>
          <Button
            kind="primary"
            tip="Everyone can come back in at once, and nothing is deleted"
            isDisabled={busy}
            onPress={() =>
              void run(async () => {
                await surely(() =>
                  api.DELETE("/v1/orgs/{org_id}/closing", { params: { path: { org_id: org.id } } }),
                );
                await onOpen();
              })
            }
          >
            Keep {org.name}
          </Button>
          <WholeExports org={org.id} />
          <StillPaying org={org.id} />
        </>
      )}
    </Plate>
  );
}
