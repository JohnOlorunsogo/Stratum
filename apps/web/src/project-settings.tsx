/** How a project is set up: for its leads and managers. */
import { type Label, newKey } from "@stratum/api-client";
import { Button, Dialog, Field } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { api, meQuery, projectQuery, queries, useLiveProject } from "./data.ts";
import { Problem, Section, Sure } from "./parts.tsx";
import { Loading, ProjectHead } from "./project.tsx";

export function ProjectSettings({ org, project }: { org: string; project: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  useLiveProject(org, project, me.user.id);
  const view = useQuery(projectQuery(org, project));
  if (view.error) throw view.error;
  if (!view.data) return <Loading />;
  const runs = view.data.actions.includes("can_edit_any_task");
  return (
    <section className="sheet" aria-labelledby="project-name">
      <ProjectHead org={org} view={view.data} />
      {runs ? (
        <Labels org={org} project={project} labels={view.data.labels} />
      ) : (
        <p>Leads and managers of this project can change its settings.</p>
      )}
    </section>
  );
}

const reload = (org: string, project: string) =>
  queries.invalidateQueries({ queryKey: ["project", org, project] });

function Labels({ org, project, labels }: { org: string; project: string; labels: Label[] }) {
  const path = { org_id: org, project_id: project };
  const [name, setName] = useState("");
  const [renaming, setRenaming] = useState<Label | null>(null);
  const [going, setGoing] = useState<Label | null>(null);
  const attempt = useRef({ name: "", key: "" });
  const { busy, problem, run } = useAction();
  const add = (e: FormEvent) => {
    e.preventDefault();
    const wanted = name.trim();
    if (!wanted) return;
    if (attempt.current.name !== wanted) attempt.current = { name: wanted, key: newKey() };
    void run(async () => {
      await api.POST("/v1/orgs/{org_id}/projects/{project_id}/labels", {
        params: { path, header: { "idempotency-key": attempt.current.key } },
        body: { name: wanted },
      });
      attempt.current = { name: "", key: "" };
      setName("");
      await reload(org, project);
    });
  };
  return (
    <Section title="Labels" about="Sort tasks your own way. Only this project uses them.">
      {labels.length === 0 && <p>No labels yet.</p>}
      <ul className="lines" aria-label="Labels">
        {labels.map((l) => (
          <li key={l.id}>
            <span className="line-title">{l.name}</span>
            <div className="row">
              <Button kind="quiet" aria-label={`Rename ${l.name}`} onPress={() => setRenaming(l)}>
                Rename
              </Button>
              <Button kind="quiet" aria-label={`Remove ${l.name}`} onPress={() => setGoing(l)}>
                Remove
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <form className="inline-form" onSubmit={add}>
        <Field label="New label" value={name} onChange={setName} maxLength={50} />
        <Button type="submit" isDisabled={busy || !name.trim()}>
          Add label
        </Button>
      </form>
      <Problem>{problem}</Problem>
      <Dialog title="Rename label" isOpen={renaming !== null} onClose={() => setRenaming(null)}>
        {renaming && (
          <Rename
            name={renaming.name}
            onSave={async (name) => {
              await api.PUT("/v1/orgs/{org_id}/projects/{project_id}/labels/{label_id}", {
                params: { path: { ...path, label_id: renaming.id } },
                body: { name },
              });
              await reload(org, project);
              setRenaming(null);
            }}
          />
        )}
      </Dialog>
      <Sure
        title={`Remove ${going?.name}?`}
        button="Remove label"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/projects/{project_id}/labels/{label_id}", {
            params: { path: { ...path, label_id: going?.id ?? "" } },
          });
          await Promise.all([
            reload(org, project),
            queries.invalidateQueries({ queryKey: ["tasks", org, project] }),
          ]);
          setGoing(null);
        }}
      >
        <p>It comes off every task that has it. The tasks themselves stay.</p>
      </Sure>
    </Section>
  );
}

export function Rename({
  name,
  onSave,
}: {
  name: string;
  onSave: (name: string) => Promise<void>;
}) {
  const [typed, setTyped] = useState(name);
  const { busy, problem, run } = useAction();
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        void run(() => onSave(typed.trim()));
      }}
    >
      <Field label="Name" value={typed} onChange={setTyped} maxLength={50} autoFocus />
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy || !typed.trim()}>
        Save
      </Button>
    </form>
  );
}
