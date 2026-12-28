/** Keys for programs that work as this person in one organization. */
import { type ApiKey, data } from "@stratum/api-client";
import { Button, Dialog, Field, Pick, Tip } from "@stratum/ui";
import { queryOptions, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { useAction } from "./action.ts";
import { api, queries } from "./data.ts";
import { Page, Problem, Section, Sure, when } from "./parts.tsx";
import { surely } from "./prove.tsx";

const keysQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["api-keys", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/api-keys", { params: { path: { org_id } } })),
  });
const LENGTHS = { "30": "30 days", "90": "90 days", "365": "1 year" } as const;
const ALLOWS = { read: "Read", write: "Read and change" } as const;

export function ApiKeys({ org }: { org: string }) {
  const { data: keys } = useSuspenseQuery(keysQuery(org));
  const mine = keys.filter((k) => k.mine);
  const others = keys.filter((k) => !k.mine);
  return (
    <Page title="API keys">
      <Section
        title="New key"
        about={
          <>
            For a program that works as you in this organization. It can never do more than you.{" "}
            <Tip text="With an example, the limits and every request there is">
              <Link to="/api">How the API works</Link>
            </Tip>
          </>
        }
      >
        <NewKey org={org} />
      </Section>
      <Section title="Your keys">
        <Keys org={org} keys={mine} none="You have no keys here." />
      </Section>
      {others.length > 0 && (
        <Section title="Keys of others" about="You see them as an administrator.">
          <Keys org={org} keys={others} none="" />
        </Section>
      )}
    </Page>
  );
}

function NewKey({ org }: { org: string }) {
  const [name, setName] = useState("");
  const [allows, setAllows] = useState<keyof typeof ALLOWS>("read");
  const [days, setDays] = useState<keyof typeof LENGTHS>("90");
  const [secret, setSecret] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const body = { name: name.trim(), days: Number(days), may_write: allows === "write" };
      const made = await surely(() =>
        data(api.POST("/v1/orgs/{org_id}/api-keys", { params: { path: { org_id: org } }, body })),
      );
      setCopied(false);
      setSecret(made.secret);
      setName("");
      await queries.invalidateQueries({ queryKey: ["api-keys", org] });
    });
  };
  return (
    <>
      <form onSubmit={submit} className="stack">
        <Field
          label="Name"
          hint="What it is for, such as Nightly report"
          value={name}
          onChange={setName}
          maxLength={100}
          isRequired
        />
        <Pick
          label="It can"
          help="Read is enough for reports. Neither can touch people, the plan or sign-in"
          value={allows}
          choices={pairs(ALLOWS)}
          onChange={setAllows}
        />
        <Pick
          label="It works for"
          help="It cannot be made longer. Make a new key before this one runs out"
          value={days}
          choices={pairs(LENGTHS)}
          onChange={setDays}
        />
        <Problem>{problem}</Problem>
        <Button
          type="submit"
          kind="primary"
          tip="Shows the key once. Have a safe place for it ready"
          isDisabled={busy || !name.trim()}
        >
          Make key
        </Button>
      </form>
      <Dialog title="Copy your key" isOpen={secret !== null} onClose={null}>
        <p>This is the only time it is shown. Whoever has it can work here as you.</p>
        <p className="key-secret code">{secret}</p>
        <div className="row">
          <Button
            kind="primary"
            onPress={() =>
              void navigator.clipboard.writeText(secret ?? "").then(() => setCopied(true))
            }
          >
            Copy
          </Button>
          <Button tip="Closes this. The key cannot be shown again" onPress={() => setSecret(null)}>
            I have kept it
          </Button>
        </div>
        <p role="status">{copied && "Copied"}</p>
      </Dialog>
    </>
  );
}

const pairs = <K extends string>(of: Record<K, string>) =>
  (Object.entries(of) as [K, string][]).map(([id, text]) => ({ id, text }));

function Keys({ org, keys, none }: { org: string; keys: ApiKey[]; none: string }) {
  const [ending, setEnding] = useState<ApiKey | null>(null);
  if (keys.length === 0) return <p>{none}</p>;
  return (
    <>
      <ul className="lines">
        {keys.map((k) => (
          <li key={k.id}>
            <div>
              <p className="line-title">{k.name}</p>
              <p className="quiet">
                {!k.mine && `${k.user_name}. `}
                {k.may_write ? ALLOWS.write : ALLOWS.read}. Begins with{" "}
                <span className="code">{k.starts_with}</span>
              </p>
              <p className="quiet">
                {k.last_used_at ? (
                  <>
                    Last used {when(k.last_used_at)}
                    {k.last_ip && ` from ${k.last_ip}`}
                  </>
                ) : (
                  "Not used yet"
                )}
                . Ends {when(k.expires_at)}
              </p>
            </div>
            <Button kind="quiet" aria-label={`End ${k.name}`} onPress={() => setEnding(k)}>
              End
            </Button>
          </li>
        ))}
      </ul>
      <Sure
        title={ending ? `End ${ending.name}?` : ""}
        button="End key"
        isOpen={ending !== null}
        onClose={() => setEnding(null)}
        onSure={async () => {
          const params = { path: { org_id: org, key_id: ending?.id as string } };
          await api.DELETE("/v1/orgs/{org_id}/api-keys/{key_id}", { params });
          await queries.invalidateQueries({ queryKey: ["api-keys", org] });
        }}
      >
        <p>Programs that use it stop working at once. This cannot be taken back.</p>
      </Sure>
    </>
  );
}
