/** AI in an organization: the switch, its models, the limit, and what goes where. */
import {
  type AiSetting,
  type AiSettingChange,
  ApiError,
  type CoreAiConnectionsConnection as Connection,
  type Connections,
  ifMatch,
  type NewConnection,
  newKey,
} from "@stratum/api-client";
import { Button, Field, Notice, Pick, Progress, Switch } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { aiSettingQuery, connectionsQuery, reloadAi, usageQuery } from "./ai-data.ts";
import { isAble, LEVELS, placeOf, readTokens, sayFeature, sayPart, sayTokens } from "./ai-words.ts";
import { api, queries } from "./data.ts";
import { Page, Problem, Section, Sure, when } from "./parts.tsx";
import { surely } from "./prove.tsx";

/** Among the organization's settings. Nothing at all before operators open AI to them. */
export function AiSection({ org }: { org: string }) {
  const { data: setting } = useQuery(aiSettingQuery(org));
  if (!setting || setting.stopped) return null;
  return (
    <Section
      title="AI"
      about="It drafts texts for people to change and post. It works with a model of your own, and never acts by itself."
    >
      <p>{setting.on ? "AI is on." : "AI is off."}</p>
      <p>
        <Link to="/o/$org/ai" params={{ org }}>
          Settings of AI
        </Link>
      </p>
    </Section>
  );
}

export function AiPage({ org }: { org: string }) {
  const { data: setting } = useSuspenseQuery(aiSettingQuery(org));
  const { data: models } = useSuspenseQuery(connectionsQuery(org));
  // To everyone else it is not there
  if (setting.stopped) throw new ApiError(404, {});
  const used = models.items.find((c) => c.used);
  return (
    <Page title="AI">
      <OnOff org={org} setting={setting} />
      <WhatIsSent used={used} />
      <Models org={org} setting={setting} models={models} />
      <Limit org={org} setting={setting} />
      <Records org={org} />
    </Page>
  );
}

async function save(org: string, now: AiSetting, body: AiSettingChange) {
  try {
    await surely(() =>
      api.PATCH("/v1/orgs/{org_id}/ai/setting", {
        params: { path: { org_id: org }, header: { "if-match": ifMatch(now.version) } },
        body,
      }),
    );
  } finally {
    await reloadAi(org);
  }
}

function OnOff({ org, setting }: { org: string; setting: AiSetting }) {
  const [asking, setAsking] = useState(false);
  const { on, in_plan } = setting;
  return (
    <Section title="On or off" about="For everyone in the organization, and for all that AI does.">
      <Switch
        label="AI"
        about="Off at first. Off, nothing goes to a model and no screen speaks of AI"
        isSelected={on}
        isDisabled={!on && !in_plan}
        onChange={() => setAsking(true)}
      />
      {!in_plan && (
        <p>
          Your plan does not include AI, so {on ? "it rests" : "it cannot be switched on"}.{" "}
          <Link to="/o/$org/plan" params={{ org }}>
            See the plans
          </Link>
        </p>
      )}
      <Sure
        title={on ? "Switch AI off?" : "Switch AI on?"}
        button={on ? "Switch off" : "Switch on"}
        isOpen={asking}
        onClose={() => setAsking(false)}
        onSure={() => save(org, setting, { on: !on })}
      >
        {on ? (
          <p>
            What is under way stops within a minute, and drafts that nobody has used yet are gone.
            What people posted stays. Your models stay connected until you remove them.
          </p>
        ) : (
          <>
            <p>
              When someone asks for a draft, titles and dates from their project go to the model
              that you connect. Nothing goes anywhere before you connect one.
            </p>
            <p>
              AI never posts, sends or changes anything. It writes a draft, and a person decides.
            </p>
          </>
        )}
      </Sure>
    </Section>
  );
}

function WhatIsSent({ used }: { used: Connection | undefined }) {
  return (
    <Section
      title="What is sent, and where"
      about="Only when someone asks for it, and only from the project they ask about."
    >
      <dl className="record">
        <dt>Where to</dt>
        <dd>
          {used ? (
            <>
              {placeOf(used)}, to the model <span className="code">{used.model}</span>
            </>
          ) : (
            "Nowhere. No model is chosen"
          )}
        </dd>
        <dt>For a status</dt>
        <dd>
          The name and dates of the project, its last status, how much of the budget is used, titles
          and dates of tasks that were finished, moved, are late, come next or wait for the client,
          how many there are, and names of files the client was asked to approve
        </dd>
        <dt>Never</dt>
        <dd>
          Who did or missed something, comments, what is in files, hours of people, rates, and
          anything the person who asks may not see
        </dd>
        <dt>To test a model</dt>
        <dd>Made-up texts and pictures, nothing of yours</dd>
        <dt>Kept here</dt>
        <dd>What was sent and answered, for 30 days. Then only the count of tokens</dd>
      </dl>
      <p className="quiet">
        A title can hold a name, if someone wrote it there. What the provider of the model keeps is
        in your agreement with them.
      </p>
    </Section>
  );
}

// --- the models -----------------------------------------------------------------

interface ModelsProps {
  org: string;
  setting: AiSetting;
  models: Connections;
}

function Models({ org, setting, models }: ModelsProps) {
  const works = setting.on && setting.in_plan;
  // The end of a test decides whether people can ask for anything, and it used tokens
  const able = models.items
    .map((c) => `${c.id} ${c.used} ${c.test.testing} ${c.test.level}`)
    .join();
  useEffect(() => {
    if (!able) return;
    void queries.invalidateQueries({ queryKey: ["me"] });
    void queries.invalidateQueries({ queryKey: usageQuery(org).queryKey });
  }, [able, org]);
  if (!works && models.items.length === 0) return null;
  const used = models.items.find((c) => c.used);
  return (
    <Section
      title="Models"
      about="Of a provider you have an account with, or on a computer of your own. Each is tested when it is added and again every night. A test uses tokens, and they count toward the monthly limit."
    >
      {models.items.length > 0 && !used && (
        <Notice tone="problem">
          <p>No model is chosen, so nobody can ask for a draft. Choose one.</p>
        </Notice>
      )}
      {works && used && !used.test.testing && !isAble(used) && (
        <Notice tone="problem">
          <p>
            The chosen model cannot do the work, so nobody gets a draft. Below is what was wrong.
            Test it again when that is solved, or use another.
          </p>
        </Notice>
      )}
      {models.items.map((c) => (
        <Model key={c.id} org={org} model={c} works={works} />
      ))}
      {works && <AddModel org={org} boxes={models.boxes} />}
    </Section>
  );
}

function Model({ org, model, works }: { org: string; model: Connection; works: boolean }) {
  const [going, setGoing] = useState(false);
  const { busy, problem, run } = useAction();
  const params = { path: { org_id: org, connection_id: model.id } };
  const { test } = model;
  const name = `${model.model} at ${placeOf(model)}`;
  const after = async (action: () => Promise<unknown>) => {
    await surely(action);
    await reloadAi(org);
  };
  return (
    <section className="domain" aria-label={name}>
      <header>
        <h3>{model.model}</h3>
        <span className="quiet">{sayPart(model, works)}</span>
        <Button kind="quiet" aria-label={`Remove ${name}`} onPress={() => setGoing(true)}>
          Remove
        </Button>
      </header>
      <dl className="record">
        <dt>Where</dt>
        <dd>{placeOf(model)}</dd>
        <dt>Good for</dt>
        <dd>{test.level ? LEVELS[test.level] : "Not known yet"}</dd>
        {test.tested_at && (
          <>
            <dt>Tested</dt>
            <dd>{when(test.tested_at)}</dd>
          </>
        )}
      </dl>
      <p role="status">
        {test.testing
          ? "It is being tested. That can take some minutes."
          : // Tried and never done says why below
            (test.tested_at || !test.trouble) && test.explanation}
      </p>
      {model.box && (
        <p className="quiet">
          It stands in the same network as the server, and is reached there without encryption.
        </p>
      )}
      {model.gone && (
        <Notice tone="problem">
          <p>Whoever runs the server no longer offers this one. Remove it, and connect another.</p>
        </Notice>
      )}
      {test.trouble && !test.testing && (
        <Notice tone="problem">
          <p>{test.trouble}</p>
        </Notice>
      )}
      <Problem>{problem}</Problem>
      {works && (
        <div className="row">
          {!model.used && (
            <Button
              isDisabled={busy}
              tip="From now on all texts go to this one, and none to the other"
              onPress={() =>
                void run(() =>
                  after(() =>
                    api.POST("/v1/orgs/{org_id}/ai/connections/{connection_id}/use", { params }),
                  ),
                )
              }
            >
              Use this one
            </Button>
          )}
          <Button
            isDisabled={busy || test.testing}
            tip="Takes some minutes and uses tokens"
            onPress={() =>
              void run(() =>
                after(() =>
                  api.POST("/v1/orgs/{org_id}/ai/connections/{connection_id}/test", { params }),
                ),
              )
            }
          >
            Test again
          </Button>
        </div>
      )}
      <Sure
        title={`Remove ${model.model}?`}
        button="Remove"
        isOpen={going}
        onClose={() => setGoing(false)}
        onSure={() =>
          after(() => api.DELETE("/v1/orgs/{org_id}/ai/connections/{connection_id}", { params }))
        }
      >
        <p>
          Its key is deleted here at once. End the key at the provider too, if nothing else uses it.
          {model.used && " Nobody can ask for a draft until you choose another model."}
        </p>
      </Sure>
    </section>
  );
}

const KNOWN = [
  { id: "anthropic", text: "Anthropic" },
  { id: "openai", text: "OpenAI" },
  { id: "other", text: "Another provider" },
];
const FORMATS = [
  { id: "openai" as const, text: "Like OpenAI" },
  { id: "anthropic" as const, text: "Like Anthropic" },
];

function AddModel({ org, boxes }: { org: string; boxes: string[] }) {
  const [where, setWhere] = useState("anthropic");
  const [speaks, setSpeaks] = useState<"openai" | "anthropic">("openai");
  const [address, setAddress] = useState("");
  const [model, setModel] = useState("");
  const [key, setKey] = useState("");
  const { busy, problem, run, clear } = useAction();
  const move = (to: string) => {
    setWhere(to);
    // It was typed for the place before, and must not go to this one
    setKey("");
    clear();
  };
  const box = where.startsWith("box ") ? where.slice(4) : null;
  const wanted = (): NewConnection => {
    const own = { model: model.trim(), ...(key.trim() ? { key: key.trim() } : {}) };
    if (box) return { box, ...own };
    if (where === "other") return { speaks, address: address.trim(), ...own };
    return { speaks: where === "openai" ? "openai" : "anthropic", ...own };
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const params = { path: { org_id: org }, header: { "idempotency-key": newKey() } };
      const body = wanted();
      await surely(() => api.POST("/v1/orgs/{org_id}/ai/connections", { params, body }));
      setModel("");
      setKey("");
      setAddress("");
      await reloadAi(org);
    });
  };
  const ready = model.trim() && (box || key.trim()) && (where !== "other" || address.trim());
  return (
    <form onSubmit={submit} className="stack" aria-label="Connect a model">
      <Pick
        label="Where it runs"
        value={where}
        choices={[
          ...boxes.map((b) => ({ id: `box ${b}`, text: `${b}, in the server’s own network` })),
          ...KNOWN,
        ]}
        onChange={move}
        isDisabled={busy}
      />
      {where === "other" && (
        <>
          <Pick
            label="How it is spoken to"
            help="Most providers and model servers take the format of OpenAI. Their documentation says so"
            value={speaks}
            choices={FORMATS}
            onChange={setSpeaks}
          />
          <Field
            label="Address"
            hint="For example https://api.example.com/v1"
            value={address}
            onChange={setAddress}
            maxLength={500}
            autoComplete="off"
            isRequired
          />
        </>
      )}
      <Field
        label="Name of the model"
        hint="Exactly as the provider writes it"
        value={model}
        onChange={setModel}
        maxLength={200}
        autoComplete="off"
        isRequired
      />
      <Field
        label="Key"
        type="password"
        hint={box ? "Only if the computer asks for one" : "Best a key made for Stratum alone"}
        help="Kept sealed and never shown again. At the provider you can set how much it may spend"
        value={key}
        onChange={setKey}
        maxLength={1000}
        autoComplete="off"
        isRequired={!box}
      />
      <Problem>{problem}</Problem>
      <Button
        type="submit"
        kind="primary"
        tip="Tests it at once, which uses tokens of your account there"
        isDisabled={busy || !ready}
      >
        Connect model
      </Button>
    </form>
  );
}

// --- how much, and what is kept ---------------------------------------------------

const month = new Intl.DateTimeFormat(undefined, {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});

function Limit({ org, setting }: { org: string; setting: AiSetting }) {
  const { data: usage } = useQuery(usageQuery(org));
  // Null: as it is saved
  const [changed, setChanged] = useState<string | null>(null);
  const typed = changed ?? sayTokens(setting.monthly_limit);
  const form = useRef<HTMLFormElement>(null);
  const { busy, problem, run } = useAction();
  const wanted = readTokens(typed);
  const now = new Date().toISOString().slice(0, 7);
  const total = usage?.months.find((m) => m.month.startsWith(now))?.total ?? 0;
  const share = setting.monthly_limit ? Math.min((100 * total) / setting.monthly_limit, 100) : 100;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (wanted === undefined) return;
    void run(async () => {
      await save(org, setting, { monthly_limit: wanted });
      setChanged(null);
      // The button has nothing to save any more, and a button that is off holds no focus
      form.current?.querySelector("input")?.focus();
    });
  };
  return (
    <Section
      title="Limit and use"
      about="Counted in tokens, pieces of about four letters, which is also how providers bill. Never by person."
    >
      {usage && (
        <div>
          <p>
            This month {sayTokens(total)} of {sayTokens(setting.monthly_limit)} tokens
          </p>
          <Progress label="Used of the monthly limit" value={share} />
        </div>
      )}
      {usage && setting.on && total >= setting.monthly_limit && (
        <Notice tone="problem">
          <p>The limit is reached. AI rests until the next month begins or you raise it.</p>
        </Notice>
      )}
      <form onSubmit={submit} className="stack" ref={form}>
        <Field
          label="Tokens a month at most"
          help="When it is reached, AI rests until the next month begins or you raise it. Months count by UTC"
          value={typed}
          onChange={setChanged}
          maxLength={20}
          error={typed && wanted === undefined ? "Write a whole number, such as 5,000,000" : null}
        />
        <Problem>{problem}</Problem>
        <Button
          type="submit"
          isDisabled={busy || wanted === undefined || wanted === setting.monthly_limit}
        >
          Save limit
        </Button>
      </form>
      {usage && usage.months.length > 0 && (
        <div className="dash-table token-use">
          <table>
            <caption className="visually-hidden">Tokens used, by month</caption>
            <thead>
              <tr>
                <th scope="col">Month</th>
                <th scope="col">For</th>
                <th scope="col">Tokens</th>
              </tr>
            </thead>
            <tbody>
              {usage.months.flatMap((m) =>
                m.features.map((f) => (
                  <tr key={`${m.month} ${f.feature}`}>
                    <th scope="row">{month.format(new Date(m.month))}</th>
                    <td>{sayFeature(f.feature)}</td>
                    <td>{sayTokens(f.read + f.written)}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}

function Records({ org }: { org: string }) {
  const [asking, setAsking] = useState(false);
  const [done, setDone] = useState(false);
  return (
    <Section
      title="What AI kept"
      about="What was sent, answered and drafted is deleted after 30 days. You can delete all of it sooner."
    >
      <Button
        tip="You are asked once more before anything is deleted"
        onPress={() => setAsking(true)}
      >
        Delete it now
      </Button>
      <p role="status">{done && "Deleted"}</p>
      <Sure
        title="Delete what AI kept?"
        button="Delete"
        isOpen={asking}
        onClose={() => setAsking(false)}
        onSure={async () => {
          await surely(() =>
            api.DELETE("/v1/orgs/{org_id}/ai/records", { params: { path: { org_id: org } } }),
          );
          setDone(true);
        }}
      >
        <p>
          All requests and drafts of everyone here are deleted, and what is under way stops. This
          cannot be taken back. Statuses that people posted stay, and so do the counts of tokens.
        </p>
      </Sure>
    </Section>
  );
}
