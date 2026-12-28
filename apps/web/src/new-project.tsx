/** Starting a project: blank, from a template, or as another one again. */
import { data, newKey, type Outline } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { Button, DateInput, Field, Find, Pick } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { api, clientsQuery, everyProjectQuery, membersQuery, meQuery, queries } from "./data.ts";
import { Page, Problem } from "./parts.tsx";
import { nameIn } from "./project.tsx";
import {
  outlineQuery,
  STARTER,
  sayOutline,
  startersQuery,
  templateQuery,
  templatesQuery,
} from "./templates.tsx";

/** A short code people can say out loud, taken from the name until they type their own. */
function codeFor(name: string): string {
  const words = name.toUpperCase().match(/[A-Z0-9]+/g) ?? [];
  const letters = words.length > 1 ? words.map((w) => w[0]).join("") : (words[0] ?? "");
  return letters.replace(/^[0-9]+/, "").slice(0, 4);
}

type From = "blank" | "template" | "project";
const NOBODY = "nobody";

interface Props {
  org: string;
  /** What to begin with, when someone chose it on another page. */
  template: string | undefined;
  version: string | undefined;
  copy: string | undefined;
}

export function NewProject({ org, ...begin }: Props) {
  const navigate = useNavigate();
  const { data: me } = useSuspenseQuery(meQuery);
  const [name, setName] = useState("");
  const [typed, setTyped] = useState<string | null>(null);
  const [client, setClient] = useState<string | null>(null);
  const [visibility, setVisibility] = useState<"private" | "organization">("private");
  const [from, setFrom] = useState<From>(
    begin.template ? "template" : begin.copy ? "project" : "blank",
  );
  const [template, setTemplate] = useState(begin.template ?? null);
  const [copy, setCopy] = useState(begin.copy ?? null);
  // Undefined until someone picks one. Only what has dates to place needs a suggestion
  const [picked, setStart] = useState<string | null>();
  const start = picked === undefined ? (from === "blank" ? null : today()) : picked;
  const [people, setPeople] = useState<Record<string, string>>({});
  const { data: clients = [] } = useQuery(clientsQuery(org));
  const templates = useQuery(templatesQuery(org));
  const starters = useQuery(startersQuery(org));
  const projects = useQuery({ ...everyProjectQuery(org), enabled: from === "project" });
  const older = useQuery({
    ...templateQuery(org, template ?? ""),
    enabled:
      from === "template" &&
      template === begin.template &&
      begin.version !== undefined &&
      !template?.startsWith(STARTER),
  });
  const copied = useQuery({
    ...outlineQuery(org, copy ?? ""),
    enabled: from === "project" && copy !== null,
  });
  const { data: everyone = [], isPending: finding } = useQuery(membersQuery(org));
  // Guests are clients, who take no part in the work
  const members = everyone.filter((m) => m.role !== "guest");
  const { busy, problem, run } = useAction();
  const attempt = useRef({ what: "", key: "" });

  const starter = starters.data?.find((s) => STARTER + s.key === template);
  const chosen = templates.data?.find((t) => t.id === template);
  const version =
    older.data && older.data.id === template
      ? older.data.versions.find((v) => v.id === begin.version)
      : chosen?.newest;
  const outline: Outline | undefined =
    from === "template"
      ? (starter ?? version)?.outline
      : from === "project"
        ? copied.data
        : undefined;
  const here = new Set(members.map((m) => m.user_id));
  // Whoever did it in the project being copied, unless they left
  const personFor = (role: Outline["roles"][number]) =>
    people[role.key] ?? (role.user_id && here.has(role.user_id) ? role.user_id : NOBODY);

  const code = typed ?? codeFor(name);
  const fits = /^[A-Z][A-Z0-9]{1,9}$/.test(code);
  const missing = from !== "blank" && !outline;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const body = {
        name: name.trim(),
        code,
        visibility,
        client_id: client,
        start_on: start,
        ...(from === "template" && version ? { template_version_id: version.id } : {}),
        ...(from === "template" && starter ? { starter: starter.key } : {}),
        ...(from === "project" ? { copy_of: copy } : {}),
        people: (outline?.roles ?? [])
          .map((r) => ({ key: r.key, user_id: personFor(r) }))
          .filter((p) => p.user_id !== NOBODY),
      };
      const what = JSON.stringify(body);
      if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
      const made = await data(
        api.POST("/v1/orgs/{org_id}/projects", {
          params: { path: { org_id: org }, header: { "idempotency-key": attempt.current.key } },
          body,
        }),
      );
      await queries.invalidateQueries({ queryKey: ["projects", org] });
      const dated = start !== null && outline?.days;
      await navigate({
        to: "/o/$org/p/$project",
        params: { org, project: made.id },
        search: dated ? { show: "gantt" } : {},
      });
    });
  };

  return (
    <Page title="New project">
      <form onSubmit={submit} className="stack new-project-pane">
        <Field label="Project name" value={name} onChange={setName} maxLength={200} isRequired />
        <Field
          label="Code"
          hint={`Tasks are numbered with it, like ${fits ? code : "WEB"}-1. 2 to 10 letters and numbers`}
          value={code}
          onChange={(v) => setTyped(v.toUpperCase())}
          maxLength={10}
          isCode
          isRequired
        />
        <Pick
          label="Start from"
          value={from}
          choices={[
            { id: "blank", text: "Nothing, a blank project" },
            { id: "template", text: "A template" },
            { id: "project", text: "A copy of another project" },
          ]}
          onChange={setFrom}
        />
        {from === "template" && (
          <Find
            // Its text is set when it first shows, so it waits for the names
            key={templates.isPending || starters.isPending ? "waiting" : "ready"}
            label="Template"
            hint={
              version && chosen && version.number < chosen.newest.number
                ? `Version ${version.number}. The newest is ${chosen.newest.number}`
                : (starter?.description ?? "Type part of its name")
            }
            value={template}
            choices={[
              ...(templates.data ?? []).map((t) => ({ id: t.id, text: t.name })),
              ...(starters.data ?? []).map((s) => ({
                id: STARTER + s.key,
                text: `${s.name} (comes with Stratum)`,
              })),
            ]}
            onChange={setTemplate}
          />
        )}
        {from === "project" && (
          <Find
            key={projects.isPending ? "waiting" : "ready"}
            label="Project to copy"
            hint={projects.isPending ? "Loading the projects" : "Type part of its name"}
            value={copy}
            choices={(projects.data ?? []).map((p) => ({ id: p.id, text: `${p.code} ${p.name}` }))}
            onChange={setCopy}
          />
        )}
        {from !== "blank" && (
          <p className="quiet" role="status">
            {outline
              ? `${sayOutline(outline)}. Progress, comments, files, hours and helpers do not come along.`
              : copied.error
                ? "This project could not be read."
                : ""}
          </p>
        )}
        <DateInput
          label="Start"
          value={start}
          onChange={setStart}
          {...(from === "blank" ? {} : { hint: "Every date follows from it. Empty for no dates" })}
        />
        {outline && !finding && outline.roles.length > 0 && (
          <fieldset className="checks">
            <legend>Who does what</legend>
            {outline.roles.map((r) => (
              <Pick
                key={r.key}
                label={`${r.name ?? `Work of ${nameIn(r.user_id ?? "", members)}`}, ${r.tasks} ${r.tasks === 1 ? "task" : "tasks"}`}
                value={personFor(r)}
                choices={[
                  { id: NOBODY, text: "Nobody yet" },
                  ...members.map((m) => ({
                    id: m.user_id,
                    text: m.user_id === me.user.id ? `${m.name} (you)` : m.name,
                  })),
                ]}
                onChange={(id) => setPeople((now) => ({ ...now, [r.key]: id }))}
              />
            ))}
            <p className="quiet">They join the project as contributors.</p>
          </fieldset>
        )}
        {clients.length > 0 && (
          <Find
            label="Client"
            hint="Leave empty for your own work"
            value={client}
            choices={clients.map((c) => ({ id: c.id, text: c.name }))}
            onChange={setClient}
          />
        )}
        <Pick
          label="Who can see it"
          value={visibility}
          choices={[
            { id: "private", text: "Only people added to it" },
            { id: "organization", text: "Everyone in the organization" },
          ]}
          onChange={setVisibility}
        />
        <Problem>{problem}</Problem>
        <Button
          type="submit"
          kind="primary"
          isDisabled={busy || !name.trim() || !fits || missing || finding}
        >
          Create project
        </Button>
      </form>
    </Page>
  );
}
