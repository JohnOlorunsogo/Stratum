/** The one stop for all of AI, and who may use it all the same. */
import type { Detail } from "@stratum/api-client/console";
import { Button } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { aiQuery, api, queries } from "./data.ts";
import { Because, Section, when } from "./parts.tsx";

const reload = () =>
  Promise.all(
    ["ai", "organization", "log"].map((k) => queries.invalidateQueries({ queryKey: [k] })),
  );

export function AiStop() {
  const { data: ai, error } = useQuery(aiQuery);
  const [doing, setDoing] = useState<"stop" | "open" | null>(null);
  const close = () => setDoing(null);
  if (!ai) {
    return (
      <Section title="AI">
        {error ? <p role="alert">The server did not answer.</p> : <p role="status">Loading</p>}
      </Section>
    );
  }
  const some = ai.let_in.length > 0;
  return (
    <Section title="AI">
      <p>
        {!ai.stopped
          ? "Open to everyone. Each organization still switches it on itself."
          : some
            ? "Stopped, except for these:"
            : "Stopped for everyone. To let one organization try it, open its page."}
      </p>
      {some && (
        <ul className="lines">
          {ai.let_in.map((o) => (
            <li key={o.id}>
              <Link to="/organizations/$org" params={{ org: o.id }}>
                {o.name}
              </Link>
            </li>
          ))}
        </ul>
      )}
      <p className="quiet">Last changed {when(ai.changed_at)}</p>
      <div className="row">
        {(!ai.stopped || some) && (
          <Button
            tip="No organization can use AI from then on. We ask for a reason first"
            onPress={() => setDoing("stop")}
          >
            Stop AI for everyone
          </Button>
        )}
        {ai.stopped && (
          <Button
            tip="All customers see it, if their plan includes it. We ask for a reason first"
            onPress={() => setDoing("open")}
          >
            Open AI to everyone
          </Button>
        )}
      </div>
      <Because
        title="Stop AI for everyone?"
        button="Stop it"
        isOpen={doing === "stop"}
        onClose={close}
        onSure={async (reason) => {
          await api.POST("/api/ai/stop", { body: { reason } });
          await reload();
        }}
      >
        <p>
          It stops at once{some && ", also for those that were let in"}. What each organization
          chose stays as it is, and everything else goes on.
        </p>
      </Because>
      <Because
        title="Open AI to everyone?"
        button="Open it"
        isOpen={doing === "open"}
        onClose={close}
        onSure={async (reason) => {
          await api.POST("/api/ai/open", { body: { reason } });
          await reload();
        }}
      >
        <p>
          Every organization whose plan includes AI can then switch it on. Where it was on before it
          was stopped, it is on again.
        </p>
      </Because>
    </Section>
  );
}

export function OrgAi({ org }: { org: Detail }) {
  const { data: ai } = useQuery(aiQuery);
  const [asking, setAsking] = useState(false);
  const params = { path: { org_id: org.id } };
  const { open, on, in_plan } = org.ai;
  const change = open ? "Take AI away" : "Let it use AI";
  return (
    <Section title="AI">
      <dl className="facts">
        <div>
          <dt>May use it</dt>
          <dd>{open ? "Yes" : "No"}</dd>
        </div>
        <div>
          <dt>In its plan</dt>
          <dd>{in_plan ? "Yes" : "No"}</dd>
        </div>
        <div>
          <dt>Its own switch</dt>
          <dd>{on ? "On" : "Off"}</dd>
        </div>
      </dl>
      {ai && !ai.stopped && (
        <p className="quiet">AI is open to everyone. You can stop it under System.</p>
      )}
      {ai?.stopped && (
        <div className="row">
          <Button
            tip={
              open
                ? "It stops there at once. We ask for a reason first"
                : "For this one only, while AI is stopped for others. We ask for a reason first"
            }
            onPress={() => setAsking(true)}
          >
            {change}
          </Button>
        </div>
      )}
      <Because
        title={open ? `Take AI away from ${org.name}?` : `Let ${org.name} use AI?`}
        button={change}
        isOpen={asking}
        onClose={() => setAsking(false)}
        onSure={async (reason) => {
          const body = { reason };
          await (open
            ? api.POST("/api/organizations/{org_id}/ai/take-out", { params, body })
            : api.POST("/api/organizations/{org_id}/ai/let-in", { params, body }));
          await reload();
        }}
      >
        <p>
          {open
            ? "It stops there at once. What its administrators chose stays as it is."
            : "Its administrators can then switch it on. Nothing runs before they do."}
        </p>
      </Because>
    </Section>
  );
}
