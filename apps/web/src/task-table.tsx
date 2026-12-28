import type { ProjectView, Task } from "@stratum/api-client";
import { day, today } from "@stratum/shared/day";
import { sayDuration } from "@stratum/shared/duration";
import { Revision, StatusMark, Tick } from "@stratum/ui";
import {
  createContext,
  type ReactNode,
  useContext,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  Cell,
  Collection,
  Column,
  type Key,
  Row,
  Table,
  TableBody,
  TableHeader,
  TableLayout,
  Virtualizer,
} from "react-aria-components";
import { sayValue } from "./custom-fields.tsx";
import type { Group } from "./look.ts";
import { PRIORITY } from "./task-words.tsx";

/** Who changed which task a moment ago, and how deep each one is. A context, so a new mark redraws
 * one cell and not the list. */
interface Beside {
  changedBy: (task: string) => string | null;
  levels: Map<string, number>;
}
export const BesideRows = createContext<Beside>({ changedBy: () => null, levels: new Map() });

export function Title({ task, view, plain }: { task: Task; view: ProjectView; plain?: boolean }) {
  const { changedBy, levels } = useContext(BesideRows);
  const [by, level] = [changedBy(task.id), levels.get(task.id) ?? 1];
  return (
    <div className="title-line" data-level={level}>
      {level > 1 && <span className="visually-hidden">Subtask, level {level}: </span>}
      <span className="title">{task.title}</span>{" "}
      {task.children > 0 && !plain && (
        <span className="progress">
          {task.children_done} of {task.children} done
        </span>
      )}{" "}
      {!plain &&
        view.labels
          .filter((l) => task.label_ids.includes(l.id))
          .map((l) => (
            <span key={l.id} className="tag">
              {l.name}
            </span>
          ))}{" "}
      {by && <Revision by={by} />}
    </div>
  );
}

interface Props {
  view: ProjectView;
  /** With names above them, or one without. */
  groups: Group[];
  /** Which to show beside the title, by id. */
  chosen: string[];
  sort: string | null;
  onSort: (sort: string) => void;
  /** Currently open task in the side panel, if any. */
  openId?: string | undefined;
  /** Ticked, by id. Null for people who can do nothing with them. */
  picked: Set<string> | null;
  onPick: (tasks: string[]) => void;
  /** When there is nothing to show. */
  empty: ReactNode;
  nameOf: (id: string | null | undefined) => string;
  onOpen: (task: string) => void;
}

interface TaskColumn {
  id: string;
  name: string;
  sorts: boolean;
  /** In pixels. The title takes what is left, and numbers what they need. */
  width: number | null;
  /** Shown from this much room. */
  from: number;
  cell: (task: Task, props: Props) => ReactNode;
}

const closed = (view: ProjectView, task: Task) =>
  ["done", "cancelled"].includes(
    view.statuses.find((s) => s.id === task.status_id)?.category ?? "",
  );

function Due({ task, view }: { task: Task; view: ProjectView }) {
  if (!task.due_on) return null;
  const late = !closed(view, task) && task.due_on < today();
  return (
    <span data-late={late || undefined}>
      {day.format(new Date(task.due_on))}
      {late && " · late"}
    </span>
  );
}

const COLUMNS: TaskColumn[] = [
  {
    id: "number",
    name: "No.",
    sorts: true,
    width: null,
    from: 480,
    cell: (t, { view }) => (
      <span className="code">
        {view.code}-{t.number}
      </span>
    ),
  },
  {
    id: "title",
    name: "Task",
    sorts: true,
    width: null,
    from: 0,
    cell: (t, { view }) => <Title task={t} view={view} />,
  },
  {
    id: "status",
    name: "Status",
    sorts: true,
    width: 140,
    from: 0,
    cell: (t, { view }) => {
      const status = view.statuses.find((s) => s.id === t.status_id);
      return status && <StatusMark category={status.category} name={status.name} />;
    },
  },
  {
    id: "owner",
    name: "Owner",
    sorts: false,
    width: 150,
    from: 720,
    cell: (t, { nameOf }) => (t.owner_id ? nameOf(t.owner_id) : (t.role ?? "No owner")),
  },
  {
    id: "contributors",
    name: "Contributors",
    sorts: false,
    width: 150,
    from: 0,
    cell: (t, { nameOf }) => t.contributor_ids.map(nameOf).join(", "),
  },
  {
    id: "priority",
    name: "Priority",
    sorts: true,
    width: 90,
    from: 0,
    cell: (t) => PRIORITY[t.priority],
  },
  {
    id: "start_on",
    name: "Start",
    sorts: true,
    width: 84,
    from: 0,
    cell: (t) => t.start_on && day.format(new Date(t.start_on)),
  },
  {
    id: "due_on",
    name: "Due",
    sorts: true,
    width: 118,
    from: 270,
    cell: (t, { view }) => <Due task={t} view={view} />,
  },
  {
    id: "estimate_secs",
    name: "Estimate",
    sorts: true,
    width: 90,
    from: 0,
    cell: (t) => t.estimate_secs !== null && sayDuration(t.estimate_secs),
  },
];
const ownColumns = (view: ProjectView): TaskColumn[] =>
  view.fields.map((f) => ({
    id: f.id,
    name: f.name,
    sorts: f.kind !== "person",
    width: 130,
    from: 0,
    cell: (t, { nameOf }) => {
      const value = t.custom[f.id];
      return value !== undefined && sayValue(f, value, nameOf);
    },
  }));

/** The title keeps at least this much. Of further columns, only as many show as there is room for:
 * the first ones here before the others. */
const TITLE = 200;
const FIRST = ["title", "status", "due_on", "number", "owner"];

function fitting(all: TaskColumn[], room: number, wide: (c: TaskColumn) => number): TaskColumn[] {
  const usual = all.filter((c) => FIRST.includes(c.id) && c.from <= room);
  let left = room - TITLE - usual.reduce((sum, c) => sum + (c.id === "title" ? 0 : wide(c)), 0);
  const more = all.filter((c) => {
    if (FIRST.includes(c.id)) return false;
    left -= wide(c);
    return left >= 0;
  });
  return all.filter((c) => usual.includes(c) || more.includes(c));
}

/** Narrower columns for a narrow list, so the title keeps most of the room. */
const TIGHT: Record<string, number> = { status: 116 };
const PHONE: Record<string, number> = { status: 104 };

/** A project's code has up to ten letters, all equally wide. */
const forNumbers = (view: ProjectView, tasks: Task[]) => {
  const longest = Math.max(1, ...tasks.map((t) => t.number));
  return Math.ceil(`${view.code}-${longest}`.length * 8.8) + 20;
};

type Line = { id: string; task: Task } | { id: string; task: null; group: Group };

export function TaskTable(props: Props) {
  const { view, groups, chosen, sort, onSort, openId, picked, onPick, empty, nameOf, onOpen } =
    props;
  const frame = useRef<HTMLDivElement>(null);
  const room = useRoom(frame);
  const phone = room > 0 && room <= 480;
  const tight = room < 720;
  const named = groups.length !== 1 || groups[0]?.text !== "";
  const lines = useMemo(
    () =>
      groups.flatMap((group): Line[] => [
        ...(named ? [{ id: `group:${group.id}`, task: null, group }] : []),
        ...group.tasks.map((task) => ({ id: task.id, task })),
      ]),
    [groups, named],
  );
  const numbers = forNumbers(
    view,
    groups.flatMap((g) => g.tasks),
  );
  const wide = (c: TaskColumn) =>
    c.id === "number"
      ? numbers
      : (((phone && PHONE[c.id]) || (tight && TIGHT[c.id]) || c.width) ?? TITLE);
  const wanted = [...COLUMNS, ...ownColumns(view)].filter(
    (c) => c.id === "title" || (chosen.includes(c.id) && !(phone && c.id === "due_on")),
  );
  // On a phone it stands under the title, which needs the room of its column
  const dueUnder = phone && chosen.includes("due_on");
  const columns = fitting(wanted, room - (picked ? TICKS : 0), wide);
  const hidden = wanted.filter((c) => !columns.includes(c) && !["number", "owner"].includes(c.id));
  const heads = columns.map((c) => c.id).join();
  return (
    <div ref={frame}>
      {hidden.length > 0 && room > 0 && (
        <p className="quiet">
          No room here for {hidden.map((c) => c.name).join(", ")}. A wider window shows more.
        </p>
      )}
      {room > 0 && lines.length > 0 && (
        <div className="tasks-pane">
          <Virtualizer layout={TableLayout} layoutOptions={LAYOUT} shouldObserveItemSize>
            <Table
              aria-label="Tasks"
              className="tasks"
              {...(picked
                ? {
                    selectionMode: "multiple" as const,
                    selectedKeys: picked,
                    // The names of groups can be reached, but not ticked
                    disabledBehavior: "selection" as const,
                    disabledKeys: named ? groups.map((g) => `group:${g.id}`) : [],
                    onSelectionChange: (keys: "all" | Set<Key>) =>
                      onPick(
                        lines.flatMap((l) =>
                          l.task && (keys === "all" || keys.has(l.id)) ? l.id : [],
                        ),
                      ),
                  }
                : {})}
              onRowAction={(id) => String(id).startsWith("group:") || onOpen(String(id))}
              {...(sort
                ? {
                    sortDescriptor: {
                      column: sort.replace(/^-/, ""),
                      direction: sort.startsWith("-") ? "descending" : "ascending",
                    } as const,
                  }
                : {})}
              onSortChange={(by) =>
                onSort(`${by.direction === "descending" ? "-" : ""}${String(by.column)}`)
              }
            >
              <TableHeader dependencies={[phone, tight, numbers, heads]}>
                {picked && (
                  <Column width={TICKS} minWidth={TICKS}>
                    <Tick />
                  </Column>
                )}
                <Collection items={columns} dependencies={[phone, tight, numbers, heads]}>
                  {(c) => (
                    <Column
                      isRowHeader={c.id === "title"}
                      allowsSorting={c.sorts}
                      width={c.id === "title" ? "1fr" : wide(c)}
                      minWidth={c.id === "title" ? 0 : null}
                    >
                      {({ sortDirection }) => (
                        <>
                          <span className="col-name">{c.name}</span>
                          {sortDirection && (
                            <span aria-hidden="true">
                              {sortDirection === "ascending" ? "↑" : "↓"}
                            </span>
                          )}
                        </>
                      )}
                    </Column>
                  )}
                </Collection>
              </TableHeader>
              <TableBody items={lines} dependencies={[view, nameOf, heads, openId, dueUnder]}>
                {(line) =>
                  line.task ? (
                    <Row
                      data-closed={closed(view, line.task) || undefined}
                      data-open={line.task.id === openId || undefined}
                    >
                      {picked && (
                        <Cell className="col-tick">
                          <Tick />
                        </Cell>
                      )}
                      <Collection items={columns}>
                        {(c) => (
                          <Cell
                            className={`col-${c.id}${c.id === "title" && dueUnder ? " with-due" : ""}`}
                          >
                            {c.cell(line.task, props)}
                            {c.id === "title" && dueUnder && (
                              <span className="due-under">
                                <Due task={line.task} view={view} />
                              </span>
                            )}
                          </Cell>
                        )}
                      </Collection>
                    </Row>
                  ) : (
                    <Row className="react-aria-Row group-row" textValue={line.group.text}>
                      <Cell colSpan={columns.length + (picked ? 1 : 0)}>
                        <span className="group-head">
                          <strong>{line.group.text}</strong>{" "}
                          <span className="count-pill">{line.group.tasks.length}</span>
                        </span>
                      </Cell>
                    </Row>
                  )
                }
              </TableBody>
            </Table>
          </Virtualizer>
        </div>
      )}
      {/* In place of the table: inside it, a link could be reached neither by mouse nor by Tab */}
      {lines.length === 0 && empty}
    </div>
  );
}
const TICKS = 40;
const LAYOUT = { estimatedRowHeight: 44, headingHeight: 36 };

/** How wide something is, kept up to date. */
export function useRoom(of: { current: HTMLElement | null }): number {
  const [room, setRoom] = useState(0);
  useLayoutEffect(() => {
    if (!of.current) return;
    setRoom(of.current.clientWidth);
    const watcher = new ResizeObserver(([e]) => e && setRoom(Math.round(e.contentRect.width)));
    watcher.observe(of.current);
    return () => watcher.disconnect();
  }, [of]);
  return room;
}
