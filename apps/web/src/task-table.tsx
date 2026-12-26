import type { ProjectView, Task } from "@stratum/api-client";
import { Revision, StatusMark } from "@stratum/ui";
import {
  createContext,
  type ReactNode,
  useContext,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import {
  Cell,
  Column,
  Row,
  Table,
  TableBody,
  TableHeader,
  TableLayout,
  Virtualizer,
} from "react-aria-components";
import { day, today } from "./day.ts";

/** Who changed which task a moment ago, and how deep each one is. A context, so a new mark redraws
 * one cell and not the list. */
interface Beside {
  changedBy: (task: string) => string | null;
  levels: Map<string, number>;
}
export const BesideRows = createContext<Beside>({ changedBy: () => null, levels: new Map() });

function Title({ task, view }: { task: Task; view: ProjectView }) {
  const { changedBy, levels } = useContext(BesideRows);
  const [by, level] = [changedBy(task.id), levels.get(task.id) ?? 1];
  return (
    <div className="title-line" data-level={level}>
      {level > 1 && <span className="visually-hidden">Subtask, level {level}: </span>}
      <span className="title">{task.title}</span>{" "}
      {task.children > 0 && (
        <span className="progress">
          {task.children_done} of {task.children} done
        </span>
      )}{" "}
      {view.labels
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
  tasks: Task[];
  nameOf: (id: string | null | undefined) => string;
  onOpen: (task: string) => void;
}

interface TaskColumn {
  id: string;
  name: string;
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

const COLUMNS: TaskColumn[] = [
  {
    id: "number",
    name: "No.",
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
    width: null,
    from: 0,
    cell: (t, { view }) => <Title task={t} view={view} />,
  },
  {
    id: "status",
    name: "Status",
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
    width: 150,
    from: 720,
    cell: (t, { nameOf }) => (t.owner_id ? nameOf(t.owner_id) : "No owner"),
  },
  {
    id: "due",
    name: "Due",
    width: 118,
    from: 0,
    cell: (t, { view }) => {
      const late = !closed(view, t) && t.due_on !== null && t.due_on < today();
      return (
        <span data-late={late || undefined}>
          {t.due_on && day.format(new Date(t.due_on))}
          {late && " · late"}
        </span>
      );
    },
  },
];
/** Narrower columns for a narrow list, so the title keeps most of the room. */
const TIGHT: Record<string, number> = { status: 116, due: 72 };

/** A project's code has up to ten letters, all equally wide. */
const forNumbers = (view: ProjectView, tasks: Task[]) => {
  const longest = Math.max(1, ...tasks.map((t) => t.number));
  return Math.ceil(`${view.code}-${longest}`.length * 8.8) + 20;
};

export function TaskTable(props: Props) {
  const { view, tasks, nameOf, onOpen } = props;
  const frame = useRef<HTMLDivElement>(null);
  const room = useRoom(frame);
  const columns = COLUMNS.filter((c) => c.from <= room);
  const tight = room < 720;
  const numbers = forNumbers(view, tasks);
  const wide = (c: TaskColumn) =>
    c.id === "number" ? numbers : (((tight && TIGHT[c.id]) || c.width) ?? "1fr");
  return (
    <div ref={frame}>
      {room > 0 && (
        <Virtualizer layout={TableLayout} layoutOptions={LAYOUT} shouldObserveItemSize>
          <Table aria-label="Tasks" className="tasks" onRowAction={(id) => onOpen(String(id))}>
            <TableHeader columns={columns} dependencies={[tight, numbers]}>
              {(c) => (
                <Column isRowHeader={c.id === "title"} width={wide(c)}>
                  {c.name}
                </Column>
              )}
            </TableHeader>
            <TableBody
              items={tasks}
              dependencies={[view, nameOf, columns.length]}
              renderEmptyState={() => (
                <div className="empty">
                  <h2>No tasks yet</h2>
                  <p>Add the first piece of work above.</p>
                </div>
              )}
            >
              {(task) => (
                <Row columns={columns} data-closed={closed(view, task) || undefined}>
                  {(c) => <Cell className={`col-${c.id}`}>{c.cell(task, props)}</Cell>}
                </Row>
              )}
            </TableBody>
          </Table>
        </Virtualizer>
      )}
    </div>
  );
}
const LAYOUT = { estimatedRowHeight: 41, headingHeight: 28 };

/** How wide something is, kept up to date. */
function useRoom(of: { current: HTMLElement | null }): number {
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
