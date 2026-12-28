/** The fields a project adds to its tasks, on its Setup page. */
import { type CustomField, ifMatch, newKey, type ProjectView } from "@stratum/api-client";
import { Area, Button, Dialog, Field, Find, Input, Pick } from "@stratum/ui";
import { type FormEvent, useId, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { api, reloadProject, reloadTasks } from "./data.ts";
import { CURRENCIES, currencyName } from "./numbers.ts";
import { Problem, Section, Sure } from "./parts.tsx";

type Kind = CustomField["kind"];
const KINDS: Record<Kind, string> = {
  text: "Text",
  number: "Number",
  money: "Money",
  date: "Date",
  person: "Person",
  choice: "Choice",
  link: "Link",
};

const about = (f: CustomField): string =>
  f.kind === "money" && f.currency
    ? currencyName(f.currency)
    : f.kind === "choice"
      ? f.choices.map((c) => c.name).join(", ")
      : KINDS[f.kind];

export function Fields({ org, view }: { org: string; view: ProjectView }) {
  const path = { org_id: org, project_id: view.id };
  const [name, setName] = useState("");
  const [kind, setKind] = useState<Kind>("text");
  const [currency, setCurrency] = useState<string | null>(null);
  const [lines, setLines] = useState("");
  const [editing, setEditing] = useState<CustomField | null>(null);
  const [going, setGoing] = useState<CustomField | null>(null);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const choices = lines
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  const body = {
    name: name.trim(),
    kind,
    ...(kind === "money" ? { currency } : {}),
    ...(kind === "choice" ? { choices } : {}),
  };
  const ready =
    body.name && (kind !== "money" || currency) && (kind !== "choice" || choices.length > 0);
  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    const what = JSON.stringify(body);
    if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
    void run(async () => {
      await api.POST("/v1/orgs/{org_id}/projects/{project_id}/fields", {
        params: { path, header: { "idempotency-key": attempt.current.key } },
        body,
      });
      attempt.current = { what: "", key: "" };
      setName("");
      setLines("");
      await reloadProject(org, view.id);
    });
  };
  return (
    <Section
      title="Fields"
      about="What this project wants to know about its tasks. They show in every task here."
    >
      {view.fields.length === 0 && <p>No fields yet.</p>}
      <ul className="lines" aria-label="Fields">
        {view.fields.map((f) => (
          <li key={f.id}>
            <div>
              <span className="line-title">{f.name}</span>
              <p className="quiet">{about(f)}</p>
            </div>
            <div className="row">
              <Button
                kind="quiet"
                tip={
                  f.kind === "choice"
                    ? "Its name and its choices"
                    : "Its name. What kind of value it holds stays"
                }
                aria-label={`Edit ${f.name}`}
                onPress={() => setEditing(f)}
              >
                Edit
              </Button>
              <Button
                kind="quiet"
                tip="Takes its values off every task. Asks first"
                aria-label={`Remove ${f.name}`}
                onPress={() => setGoing(f)}
              >
                Remove
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <form className="stack" onSubmit={add}>
        <div className="pair">
          <Field label="New field" value={name} onChange={setName} maxLength={60} />
          <Pick
            label="Holds"
            help="What kind of value it takes. This cannot be changed later"
            value={kind}
            choices={Object.entries(KINDS).map(([id, text]) => ({ id: id as Kind, text }))}
            onChange={setKind}
          />
        </div>
        {kind === "money" && (
          <Find
            label="Currency"
            help="The same on every task. It cannot be changed later"
            value={currency}
            choices={CURRENCIES}
            onChange={setCurrency}
          />
        )}
        {kind === "choice" && (
          <Area label="Choices" hint="One on each line" value={lines} onChange={setLines} />
        )}
        <div className="row">
          <Button
            type="submit"
            tip="Every task here gets it, empty at first"
            isDisabled={busy || !ready}
          >
            Add field
          </Button>
        </div>
      </form>
      <Problem>{problem}</Problem>
      <Dialog title="Edit field" isOpen={editing !== null} onClose={() => setEditing(null)}>
        {editing && (
          <Edit
            field={editing}
            onSave={async (change) => {
              await api.PUT("/v1/orgs/{org_id}/projects/{project_id}/fields/{field_id}", {
                params: {
                  path: { ...path, field_id: editing.id },
                  header: { "if-match": ifMatch(editing.version) },
                },
                body: change,
              });
              await reloadTasks(org, view.id);
              setEditing(null);
            }}
          />
        )}
      </Dialog>
      <Sure
        title={`Remove ${going?.name}?`}
        button="Remove field"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/projects/{project_id}/fields/{field_id}", {
            params: { path: { ...path, field_id: going?.id ?? "" } },
          });
          await reloadTasks(org, view.id);
        }}
      >
        <p>Its values come off every task. The history of each task keeps what they were.</p>
      </Sure>
    </Section>
  );
}

interface Change {
  name: string;
  choices?: { id?: string; name: string }[];
}

function Edit({ field, onSave }: { field: CustomField; onSave: (c: Change) => Promise<void> }) {
  const [name, setName] = useState(field.name);
  const [choices, setChoices] = useState<{ key: string; id?: string; name: string }[]>(
    field.choices.map((c) => ({ ...c, key: c.id })),
  );
  const { busy, problem, run } = useAction();
  const heading = useId();
  const isChoice = field.kind === "choice";
  const named = choices.filter((c) => c.name.trim());
  const goes = field.choices.filter((c) => !named.some((n) => n.id === c.id));
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        const kept = named.map((c) => ({ ...(c.id ? { id: c.id } : {}), name: c.name.trim() }));
        void run(() => onSave({ name: name.trim(), ...(isChoice ? { choices: kept } : {}) }));
      }}
    >
      <Field label="Name" value={name} onChange={setName} maxLength={60} autoFocus />
      {isChoice && (
        <fieldset className="choices" aria-labelledby={heading}>
          <p id={heading} className="panel-label">
            Choices
          </p>
          {choices.map((c, i) => (
            <div key={c.key} className="new-subtask">
              <Input
                aria-label={`Choice ${i + 1}`}
                value={c.name}
                maxLength={100}
                onChange={(e) => {
                  const next = e.target.value;
                  setChoices((all) => all.map((x) => (x.key === c.key ? { ...x, name: next } : x)));
                }}
              />
              <Button
                kind="quiet"
                aria-label={`Remove choice ${i + 1}`}
                onPress={() => setChoices((all) => all.filter((x) => x.key !== c.key))}
              >
                Remove
              </Button>
            </div>
          ))}
          <div className="row">
            <Button onPress={() => setChoices((all) => [...all, { key: newKey(), name: "" }])}>
              Add choice
            </Button>
          </div>
          {goes.length > 0 && (
            <p role="status">
              {goes.map((c) => c.name).join(", ")} will come off every task that has it.
            </p>
          )}
        </fieldset>
      )}
      <Problem>{problem}</Problem>
      <Button
        type="submit"
        kind="primary"
        isDisabled={busy || !name.trim() || (isChoice && named.length === 0)}
      >
        Save
      </Button>
    </form>
  );
}
