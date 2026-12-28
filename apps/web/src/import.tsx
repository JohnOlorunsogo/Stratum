/** Tasks from a spreadsheet. Every answer is checked at once, and nothing is saved until asked. */
import {
  ApiError,
  data,
  type ImportedTasks,
  newKey,
  type Preview,
  type SeenColumn,
} from "@stratum/api-client";
import { Button, Check, type Choice, FileButton, Find, Notice, Pick } from "@stratum/ui";
import { hasScene, Scene } from "@stratum/ui/art";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { useAction, words } from "./action.ts";
import { api, everyProjectQuery, projectQuery, queries, reloadTasks } from "./data.ts";
import { Page, Problem, Section } from "./parts.tsx";
import { onDay } from "./projects.tsx";
import { decoded } from "./text-file.ts";

type Column = Required<Omit<SeenColumn, "name" | "samples">>;

/** How the person wants the file read. What is null is guessed by the server. */
interface Reading {
  columns: Column[] | null;
  project_id: string | null;
  dates: Preview["dates"] | null;
  statuses: Record<string, string>;
  leave_people_out: boolean;
}

const TARGETS: Record<Exclude<NonNullable<Column["to"]>, "field">, string> = {
  title: "Title",
  project: "Project",
  description: "Description",
  status: "Status",
  priority: "Priority",
  owner: "Owner, by email",
  contributors: "Contributors, by email",
  labels: "Labels",
  start: "Start",
  due: "Due",
  estimate: "Estimate, in hours",
  key: "Its number in the file",
  parent: "The task it is part of",
};
const NONE = "none";
/** 4 May nearly everywhere, 5 April only where people write the month first. */
const USUAL_DATES: Preview["dates"] = /^0?1\D/.test(
  new Intl.DateTimeFormat().format(new Date(2030, 0, 13)),
)
  ? "month_first"
  : "day_first";
const PRIORITY = ["Critical", "High", "Normal", "Low"];
const LARGEST = 5_000_000;

interface Props {
  org: string;
  /** Already chosen, when coming from a project. */
  project: string | undefined;
}

export function Import({ org, project }: Props) {
  const [file, setFile] = useState<{ name: string; csv: string; key: string } | null>(null);
  const [reading, setReading] = useState<Reading>(() => fresh(project));
  const [done, setDone] = useState<ImportedTasks | null>(null);
  const { busy, problem, run } = useAction();
  const body = { csv: file?.csv ?? "", usual_dates: USUAL_DATES, ...reading };
  const check = useQuery({
    queryKey: ["import", org, file?.key, reading],
    queryFn: () =>
      data(
        api.POST("/v1/orgs/{org_id}/imports/check", { params: { path: { org_id: org } }, body }),
      ),
    enabled: file !== null,
    // While answers are checked again. Another file starts from nothing
    placeholderData: (last, of) => (of?.queryKey[2] === file?.key ? last : undefined),
    // Names of people and projects do not stay in memory once the page is left
    gcTime: 0,
    retry: false,
  });
  const open = async (picked: File) => {
    const csv = decoded(await picked.arrayBuffer());
    setDone(null);
    setReading(fresh(project));
    setFile({ name: picked.name, csv, key: newKey() });
  };
  const change = (now: Partial<Reading>) => setReading((was) => ({ ...was, ...now }));
  const save = async (plan: string) => {
    try {
      const made = await data(
        api.POST("/v1/orgs/{org_id}/imports", {
          params: { path: { org_id: org }, header: { "idempotency-key": file?.key ?? newKey() } },
          body: { ...body, plan },
        }),
      );
      setDone(made);
      setFile(null);
      await Promise.all([
        queries.invalidateQueries({ queryKey: ["projects", org] }),
        ...made.projects.flatMap((p) => (p.id ? [reloadTasks(org, p.id)] : [])),
      ]);
    } catch (e) {
      if (e instanceof ApiError && e.code === "changed_since_check") await check.refetch();
      throw e;
    }
  };
  // A refused file has no preview of its own, and the last one's would mislead
  const seen = file && !check.error ? check.data : undefined;
  const startArt = hasScene("import-start");
  return (
    <Page title="Import tasks">
      {done && <Done org={org} done={done} />}
      <Section
        title="The file"
        about="Up to 5,000 tasks as CSV, which every spreadsheet can save. The first row names the columns."
        solid={startArt}
      >
        {startArt && (
          <div className="spot-art" aria-hidden="true">
            <Scene name="import-start" />
          </div>
        )}
        <FileButton
          accept={[".csv", ".tsv", ".txt", "text/csv", "text/plain"]}
          tip="You see what would become of it first. Nothing is saved yet"
          onPick={(picked) =>
            void run(async () => {
              if (picked.size > LARGEST)
                throw new ApiError(422, { title: "This file is larger than 5 MB. Split it first" });
              await open(picked);
            })
          }
        >
          {file ? "Choose another file" : "Choose a CSV file"}
        </FileButton>
        {file && (
          <p>
            <strong>{file.name}</strong>
            {seen && `, ${seen.tasks} ${seen.tasks === 1 ? "task" : "tasks"}`}
          </p>
        )}
        {file && check.isPending && <p role="status">Reading the file</p>}
        <Problem>{problem ?? (check.error ? words(check.error) : null)}</Problem>
        {file && check.error && <Button onPress={() => void check.refetch()}>Check again</Button>}
      </Section>
      {file && seen && (
        <>
          <Reads {...{ org, seen, reading, change }} />
          <Troubles seen={seen} reading={reading} change={change} />
          <Ready seen={seen} />
          <div className="row import-go">
            <Button
              kind="primary"
              tip="All of the tasks or none. People who are given some are told"
              isDisabled={busy || !seen.plan || check.isPlaceholderData}
              onPress={() => {
                const { plan } = seen;
                if (plan) void run(() => save(plan));
              }}
            >
              {busy ? "Importing…" : `Import ${seen.tasks} ${seen.tasks === 1 ? "task" : "tasks"}`}
            </Button>
            <p className="quiet" role="status">
              {check.isFetching
                ? "Checking again"
                : seen.plan
                  ? "Nothing is saved until you press this."
                  : "Put the points above right first."}
            </p>
          </div>
        </>
      )}
    </Page>
  );
}

const fresh = (project: string | undefined): Reading => ({
  columns: null,
  project_id: project ?? null,
  dates: null,
  statuses: {},
  leave_people_out: false,
});

// --- how the file is read -----------------------------------------------------

interface ReadsProps {
  org: string;
  seen: Preview;
  reading: Reading;
  change: (now: Partial<Reading>) => void;
}

function Reads({ org, seen, reading, change }: ReadsProps) {
  const projects = useQuery(everyProjectQuery(org));
  const id = reading.project_id;
  const project = useQuery({ ...projectQuery(org, id ?? ""), enabled: id !== null });
  // Their own answers go before the last reply, which can be older
  const columns = seen.columns.map((c, i) => ({ ...c, ...reading.columns?.[i] }));
  const named = columns.some((c) => c.to === "project");
  const dated = columns.some((c) => ["start", "due", "field"].includes(c.to ?? ""));
  const own = project.data?.fields.map((f) => f.name) ?? [];
  const setColumn = (at: number, to: Column) =>
    change({
      columns: columns.map((c, i) =>
        i === at ? to : { to: c.to ?? null, field: c.field ?? null },
      ),
    });
  return (
    <>
      <Section
        title="Where they go"
        about={
          named
            ? "The file names a project for each task. One you do not have yet is made for you, private."
            : "Or say below which column names the project."
        }
      >
        <Find
          label={named ? "Project for tasks that name none" : "Project"}
          hint={projects.isPending ? "Loading the projects" : "Type part of its name"}
          value={id}
          choices={(projects.data ?? []).map((p) => ({ id: p.id, text: `${p.code} ${p.name}` }))}
          onChange={(project_id) => change({ project_id })}
        />
      </Section>
      <section className="section import-wide" aria-label="Columns">
        <div className="section-about">
          <h2>Columns</h2>
          <p>What each column of the file becomes.</p>
        </div>
        <div className="import-columns">
          {columns.map((c, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: columns never move, and names repeat
            <div key={i}>
              <Pick
                label={c.name}
                value={c.to === "field" ? `field:${c.field ?? c.name}` : (c.to ?? NONE)}
                choices={targets(c, own)}
                onChange={(to) => setColumn(i, column(to))}
              />
              <p className="quiet import-samples">{c.samples.join(" · ") || "Empty"}</p>
            </div>
          ))}
        </div>
      </section>
      {(seen.words.length > 0 || dated) && (
        <section className="section import-wide" aria-label="Words">
          <div className="section-about">
            <h2>Words and dates</h2>
            {seen.words.length > 0 && <p>Statuses in the file that go by another name here.</p>}
          </div>
          <div className="import-columns">
            {dated && (
              <Pick
                label="Dates like 04/05/2026"
                help="Dates such as 2026-05-04 or 4 May 2026 are read the same either way"
                value={reading.dates ?? seen.dates}
                choices={[
                  { id: "day_first", text: "4 May, day first" },
                  { id: "month_first", text: "5 April, month first" },
                ]}
                onChange={(dates) => change({ dates })}
              />
            )}
            {seen.words.map((w) => (
              <Pick
                key={w.word}
                label={`${w.word} (${w.tasks})`}
                value={reading.statuses[w.word] ?? w.means ?? NONE}
                choices={[
                  ...(w.means ? [] : [{ id: NONE, text: "Choose a status" }]),
                  ...seen.status_names.map((n) => ({ id: n, text: n })),
                ]}
                onChange={(means) =>
                  means !== NONE && change({ statuses: { ...reading.statuses, [w.word]: means } })
                }
              />
            ))}
          </div>
        </section>
      )}
    </>
  );
}

function targets(c: SeenColumn, own: string[]): Choice<string>[] {
  const fields = [...new Set([...own, c.name, ...(c.field ? [c.field] : [])])];
  return [
    { id: NONE, text: "Leave out" },
    ...Object.entries(TARGETS).map(([id, text]) => ({ id, text })),
    ...fields.map((f) => ({ id: `field:${f}`, text: `Field “${f}”` })),
  ];
}

const column = (id: string): Column =>
  id === NONE
    ? { to: null, field: null }
    : id.startsWith("field:")
      ? { to: "field", field: id.slice("field:".length) }
      : { to: id as keyof typeof TARGETS, field: null };

// --- what is in the way ---------------------------------------------------------

function Troubles({ seen, reading, change }: Omit<ReadsProps, "org">) {
  const people = Object.keys(seen.people_left_out);
  if (seen.troubles.length === 0 && people.length === 0) return null;
  const more = seen.trouble_count - seen.troubles.length;
  return (
    <section className="section import-wide" aria-label="To put right">
      <div className="section-about">
        <h2>To put right</h2>
        {seen.trouble_count > 0 && (
          <p>
            {seen.trouble_count} {seen.trouble_count === 1 ? "point" : "points"}. Change the answers
            above, or the file itself and choose it again.
          </p>
        )}
      </div>
      <div className="section-body">
        {people.length > 0 && (
          <Check
            help="The tasks come in without them. A file never lets anyone into a project"
            isSelected={reading.leave_people_out}
            onChange={(leave_people_out) => change({ leave_people_out })}
          >
            Import without the {people.length === 1 ? "person" : `${people.length} people`} who
            cannot be given these tasks: {people.slice(0, 5).join(", ")}
            {people.length > 5 && ` and ${people.length - 5} more`}
          </Check>
        )}
        {seen.troubles.length > 0 && (
          <div className="import-scroll">
            <table className="list" aria-label="To put right">
              <thead>
                <tr>
                  <th scope="col">Row</th>
                  <th scope="col">Column</th>
                  <th scope="col">What to change</th>
                </tr>
              </thead>
              <tbody>
                {seen.troubles.map((t, i) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: one row can have the same twice
                  <tr key={i}>
                    <td>{t.row ?? "All"}</td>
                    <td>{t.column}</td>
                    <td>{t.says}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {more > 0 && <p className="quiet">And {more} more like these.</p>}
      </div>
    </section>
  );
}

// --- what will be saved -----------------------------------------------------------

function Ready({ seen }: { seen: Preview }) {
  if (seen.projects.length === 0) return null;
  return (
    <section className="section import-wide" aria-label="What you get">
      <div className="section-about">
        <h2>What you get</h2>
      </div>
      <div className="section-body">
        <ul className="lines">
          {seen.projects.map((p) => (
            <li key={p.id ?? p.name}>
              <p>
                {p.code && <span className="code">{p.code}</span>} <strong>{p.name}</strong>
                {!p.id && " (new)"}: {p.tasks} {p.tasks === 1 ? "task" : "tasks"}
                {p.new_labels.length > 0 && `, new labels ${p.new_labels.join(", ")}`}
              </p>
            </li>
          ))}
        </ul>
        <div className="import-scroll">
          <table className="list" aria-label="First tasks">
            <thead>
              <tr>
                <th scope="col">Row</th>
                <th scope="col">Task</th>
                <th scope="col">Status</th>
                <th scope="col">Priority</th>
                <th scope="col">Start</th>
                <th scope="col">Due</th>
              </tr>
            </thead>
            <tbody>
              {seen.rows.map((r) => (
                <tr key={r.row}>
                  <td>{r.row}</td>
                  <th scope="row">
                    <span className="title">{r.title || "No title"}</span>
                    {r.parent && <span className="quiet under">Part of {r.parent}</span>}
                  </th>
                  <td>{r.status}</td>
                  <td>{PRIORITY[r.priority]}</td>
                  <td>{r.start_on && onDay(r.start_on)}</td>
                  <td>{r.due_on && onDay(r.due_on)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {seen.tasks > seen.rows.length && (
          <p className="quiet">The first {seen.rows.length}, as Stratum reads them.</p>
        )}
      </div>
    </section>
  );
}

function Done({ org, done }: { org: string; done: ImportedTasks }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => box.current?.focus(), []);
  return (
    <div ref={box} tabIndex={-1} className="bulk-result">
      <Notice>
        <p>
          <strong>
            {done.tasks} {done.tasks === 1 ? "task" : "tasks"} imported.
          </strong>
        </p>
        <ul className="skipped">
          {done.projects.map((p) => (
            <li key={p.id}>
              {p.id && (
                <Link to="/o/$org/p/$project" params={{ org, project: p.id }}>
                  {p.name}
                </Link>
              )}
              : {p.tasks}
            </li>
          ))}
        </ul>
      </Notice>
    </div>
  );
}
