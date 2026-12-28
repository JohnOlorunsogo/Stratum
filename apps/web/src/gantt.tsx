import type { Dependency, ProjectView, Task } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { Button, Pick } from "@stratum/ui";
import { type MouseEvent, type ReactNode, useMemo, useRef, useState } from "react";
import { useMove } from "react-aria";
import {
  Button as AriaButton,
  Cell,
  Column,
  Row,
  Table,
  TableBody,
  TableHeader,
  TableLayout,
  Tooltip,
  TooltipTrigger,
  Virtualizer,
} from "react-aria-components";
import type { Group } from "./look.ts";
import { Title, useRoom } from "./task-table.tsx";
import {
  arrow,
  type Dates,
  type Day,
  dateOf,
  dayOf,
  daysOf,
  type End,
  fitting,
  marks,
  route,
  type Scale,
  stripes,
  saySpan as words,
  xOf,
  ZOOMS,
  type Zoom,
} from "./timeline.ts";

/** Moved as a whole, made longer or shorter, or by dates that are still to be typed. */
export type How = "place" | "stretch" | "ask";

interface Props {
  view: ProjectView;
  groups: Group[];
  links: Dependency[];
  /** Working days each open task can slip before the project ends later. */
  slack: Map<string, number>;
  baseline: Map<string, Dates>;
  works: (day: Day) => boolean;
  /** Dates being tried out, the one that is moved included. */
  tried: Map<string, Dates>;
  mayMove: (task: Task) => boolean;
  onMove: (task: Task, dates: Dates, how: How) => void;
  onOpen: (task: string) => void;
  empty: ReactNode;
}

const ROW = 38;
const HEAD = 48;
const LAYOUT = { rowHeight: ROW, headingHeight: HEAD };
const BAR = 18;
const TARGET = 24;

type Line = { id: string; task: Task } | { id: string; task: null; group: Group };

/** From the first day to the last, both included. */
interface Span {
  from: Day;
  to: Day;
}
const spanOf = (d: Dates): Span | null => {
  const [from, to] = [d.start_on ?? d.due_on, d.due_on ?? d.start_on];
  return from && to ? { from: dayOf(from), to: dayOf(to) } : null;
};
/** From one date, only that one moves. */
const datesOf = (was: Dates, span: Span): Dates => ({
  start_on: was.start_on && dateOf(span.from),
  due_on: was.due_on && dateOf(span.to),
});

export function TaskGantt(props: Props) {
  const { view, groups, links, slack, works, tried, onOpen, empty } = props;
  const frame = useRef<HTMLDivElement>(null);
  const room = useRoom(frame);
  const now = dayOf(today());
  const named = groups.length !== 1 || groups[0]?.text !== "";
  const lines = useMemo(
    () =>
      groups.flatMap((group): Line[] => [
        ...(named ? [{ id: `group:${group.id}`, task: null, group }] : []),
        ...group.tasks.map((task) => ({ id: task.id, task })),
      ]),
    [groups, named],
  );
  const [looked, setLooked] = useState<{ zoom: Zoom; from: Day } | null>(null);
  // Fitted once, so it does not jump while someone moves things
  const [first] = useState(() =>
    fitting(
      lines.flatMap((l) => {
        const span = l.task && spanOf(l.task);
        return span ? [span.from, span.to] : [];
      }),
      now,
    ),
  );
  const { zoom, from } = looked ?? first;
  const names = Math.round(Math.min(380, Math.max(130, room * 0.34)));
  const scale = useMemo<Scale>(
    () => ({ from, days: daysOf(zoom), width: Math.max(0, room - names) }),
    [from, zoom, room, names],
  );
  const { above, below } = useMemo(() => marks(scale), [scale]);
  const off = useMemo(() => stripes(scale, works), [scale, works]);
  const step = Math.round(scale.days / 3);
  const height = lines.length * ROW;
  return (
    <div>
      <div className="gantt-tools">
        <Pick
          label="Show"
          value={zoom}
          choices={[...ZOOMS]}
          onChange={(z) => setLooked({ zoom: z, from })}
        />
        <Button
          tip="Shows an earlier stretch of time. No task moves"
          onPress={() => setLooked({ zoom, from: from - step })}
        >
          Earlier
        </Button>
        <Button onPress={() => setLooked({ zoom, from: now - Math.round(scale.days / 4) })}>
          Today
        </Button>
        <Button
          tip="Shows a later stretch of time. No task moves"
          onPress={() => setLooked({ zoom, from: from + step })}
        >
          Later
        </Button>
      </div>
      <div ref={frame} className="gantt">
        {room > 0 && lines.length > 0 && (
          <>
            <div
              className="gantt-back"
              aria-hidden="true"
              style={{ left: names, top: HEAD, height }}
            >
              {off.map((s) => (
                <div
                  key={s.from}
                  className="gantt-off"
                  style={{ left: xOf(scale, s.from), width: (s.days * scale.width) / scale.days }}
                />
              ))}
              {above.map((m) => (
                <div key={m.day} className="gantt-month" style={{ left: xOf(scale, m.day) }} />
              ))}
              {now >= from && now < from + scale.days && (
                <div className="gantt-today" style={{ left: xOf(scale, now + 0.5) }} />
              )}
            </div>
            <Virtualizer layout={TableLayout} layoutOptions={LAYOUT}>
              <Table
                aria-label="Plan"
                className="tasks gantt-rows"
                onRowAction={(id) => String(id).startsWith("group:") || onOpen(String(id))}
              >
                <TableHeader dependencies={[scale]}>
                  <Column id="title" isRowHeader width={names}>
                    Task
                  </Column>
                  <Column id="time" width={scale.width} textValue="Dates">
                    <span className="visually-hidden">Dates</span>
                    <div className="gantt-scale" aria-hidden="true">
                      {[above, below].map((row, i) => (
                        // biome-ignore lint/suspicious/noArrayIndexKey: always the same two
                        <div key={i}>
                          {row.map((m) => (
                            <span key={m.day} style={{ left: xOf(scale, m.day) }}>
                              {m.text}
                            </span>
                          ))}
                        </div>
                      ))}
                    </div>
                  </Column>
                </TableHeader>
                <TableBody items={lines} dependencies={[view, scale, slack, tried, props.baseline]}>
                  {(line) =>
                    line.task ? (
                      <Row textValue={line.task.title}>
                        <Cell className="col-title">
                          <Title task={line.task} view={view} plain />
                        </Cell>
                        <Cell className="col-time">
                          <Lane {...props} task={line.task} scale={scale} />
                        </Cell>
                      </Row>
                    ) : (
                      <Row className="react-aria-Row group-row" textValue={line.group.text}>
                        <Cell colSpan={2}>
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
            <Ties {...{ lines, links, slack, tried, scale }} left={names} height={height} />
          </>
        )}
        {lines.length === 0 && empty}
      </div>
    </div>
  );
}

interface TiesProps extends Pick_<Props, "links" | "slack" | "tried"> {
  lines: Line[];
  scale: Scale;
  left: number;
  height: number;
}
type Pick_<T, K extends keyof T> = { [P in K]: T[P] };

/** All links in two strokes, however many there are. Screen readers hear of them in each task. */
function Ties({ lines, links, slack, tried, scale, left, height }: TiesProps) {
  const drawn = useMemo(() => {
    const at = new Map(lines.flatMap((l, i) => (l.task ? [[l.id, { i, task: l.task }]] : [])));
    const end = (id: string, last: boolean): End | null => {
      const found = at.get(id);
      const span = found && spanOf(tried.get(id) ?? found.task);
      if (!found || !span) return null;
      const x = found.task.milestone ? span.to + 0.5 : last ? span.to + 1 : span.from;
      const beside = found.task.milestone ? (last ? 7 : -7) : 0;
      return { x: xOf(scale, x) + beside, y: found.i * ROW + ROW / 2, right: last };
    };
    const paths = { plain: "", critical: "", heads: "", criticalHeads: "" };
    for (const link of links) {
      const [a, b] = [
        end(link.before_id, link.kind[0] === "F"),
        end(link.after_id, link.kind[1] === "F"),
      ];
      if (!a || !b || (a.x < 0 && b.x < 0) || (a.x > scale.width && b.x > scale.width)) continue;
      const critical = slack.get(link.before_id) === 0 && slack.get(link.after_id) === 0;
      paths[critical ? "critical" : "plain"] += route(a, b, ROW);
      paths[critical ? "criticalHeads" : "heads"] += arrow(b);
    }
    return paths;
  }, [lines, links, slack, tried, scale]);
  return (
    <svg
      className="gantt-ties"
      aria-hidden="true"
      width={scale.width}
      height={height}
      style={{ left, top: HEAD }}
    >
      <path d={drawn.plain} />
      <path d={drawn.critical} data-critical="" />
      <path d={drawn.heads} data-head="" />
      <path d={drawn.criticalHeads} data-head="" data-critical="" />
    </svg>
  );
}

/** The stretch of time beside one task. */
function Lane({
  view,
  task,
  scale,
  slack,
  baseline,
  tried,
  mayMove,
  onMove,
  onOpen,
}: Props & { task: Task; scale: Scale }) {
  const now = tried.get(task.id);
  const [pull, setPull] = useState<{ side: Side; px: number } | null>(null);
  const each = scale.width / scale.days;
  const span = spanOf(now ?? task);
  const may = mayMove(task);
  const pulled = span && pull ? pulledBy(span, pull.side, Math.round(pull.px / each), task) : span;
  const status = view.statuses.find((s) => s.id === task.status_id);
  const free = slack.get(task.id);
  const said = [
    `${view.code}-${task.number}: ${words(now ?? task)}`,
    task.milestone && "milestone",
    status && ["done", "cancelled"].includes(status.category) && status.name,
    free === 0 && "critical",
    free !== undefined && free > 0 && `can slip ${free} working ${free === 1 ? "day" : "days"}`,
  ]
    .filter(Boolean)
    .join(", ");
  // For those who see the bar: what its place and its thick edge mean
  const tip = `${words(now ?? task)}${
    free === 0
      ? ". Critical: if it slips, the project ends later"
      : free
        ? `. Can slip ${free} working ${free === 1 ? "day" : "days"} before the project ends later`
        : ""
  }`;
  // Kept outside React's state too: the last movement and the release come in one go
  const px = useRef(0);
  const handles = (side: Side) => ({
    onMoveStart: () => {
      px.current = 0;
    },
    onMove: (by: number) => {
      px.current += by;
      setPull({ side, px: px.current });
    },
    onMoveEnd: () => {
      const days = Math.round(px.current / each);
      setPull(null);
      if (span && days !== 0) {
        const dates = datesOf(now ?? task, pulledBy(span, side, days, task));
        onMove(task, dates, side === "both" ? "place" : "stretch");
      }
    },
  });
  const whole = handles("both");
  if (!span || !pulled)
    return (
      <div className="lane">
        {may && (
          <AriaButton className="lane-none" onPress={() => onMove(task, task, "ask")}>
            Set dates
          </AriaButton>
        )}
      </div>
    );
  const [x, width] = [xOf(scale, pulled.from), (pulled.to - pulled.from + 1) * each];
  const before = baseline.get(task.id);
  const planned = before && spanOf(before);
  const old = now && spanOf(task);
  const outside =
    pulled.to < scale.from ? "left" : pulled.from >= scale.from + scale.days ? "right" : null;
  const shape = task.milestone ? "milestone" : task.children > 0 ? "parent" : "task";
  return (
    <div className="lane">
      {planned && <Shadow className="bar-planned" span={planned} {...{ scale, task }} />}
      {old && <Shadow className="bar-old" span={old} {...{ scale, task }} />}
      <Bar
        side={outside}
        shape={shape}
        style={
          outside
            ? {}
            : task.milestone
              ? { left: x + width / 2 - TARGET / 2, width: TARGET }
              : { left: x, width: Math.max(4, width) }
        }
        label={said}
        tip={tip}
        isPulled={pull !== null}
        data={{
          category: status?.category,
          critical: free === 0,
          tried: now !== undefined || pull !== null,
        }}
        move={may && !outside ? whole : null}
        onPress={() => (may ? onMove(task, now ?? task, "ask") : onOpen(task.id))}
      >
        {outside && words(now ?? task)}
      </Bar>
      {may && !outside && !task.milestone && task.start_on && task.due_on && (
        <>
          <Handle {...handles("from")} style={{ left: x - 3 }} />
          <Handle {...handles("to")} style={{ left: x + width - 5 }} />
        </>
      )}
    </div>
  );
}

type Side = "from" | "to" | "both";
function pulledBy(span: Span, side: Side, days: number, task: Task): Span {
  if (side === "both" || task.milestone) return { from: span.from + days, to: span.to + days };
  if (side === "from") return { from: Math.min(span.from + days, span.to), to: span.to };
  return { from: span.from, to: Math.max(span.to + days, span.from) };
}

function Shadow({
  className,
  span,
  scale,
  task,
}: {
  className: string;
  span: Span;
  scale: Scale;
  task: Task;
}) {
  const each = scale.width / scale.days;
  const [x, width] = [xOf(scale, span.from), (span.to - span.from + 1) * each];
  return (
    <span
      className={className}
      data-milestone={task.milestone || undefined}
      style={
        task.milestone
          ? { left: x + width / 2 - BAR / 2, width: BAR }
          : { left: x, width: Math.max(4, width) }
      }
    />
  );
}

interface Moves {
  onMoveStart: () => void;
  onMove: (px: number) => void;
  onMoveEnd: () => void;
}

/** Follows a mouse or a finger. By keyboard the dates are typed instead, so arrow keys stay with
 * the table. */
function usePull(moves: Moves) {
  const { moveProps } = useMove({
    onMoveStart: moves.onMoveStart,
    onMove: (e) => moves.onMove(e.deltaX),
    onMoveEnd: moves.onMoveEnd,
  });
  const { onKeyDown: _, ...rest } = moveProps;
  return rest;
}
const NOTHING: Moves = { onMoveStart: () => {}, onMove: () => {}, onMoveEnd: () => {} };

interface BarProps {
  side: "left" | "right" | null;
  shape: "task" | "parent" | "milestone";
  style: React.CSSProperties;
  label: string;
  tip: string;
  isPulled: boolean;
  data: { category: string | undefined; critical: boolean; tried: boolean };
  move: Moves | null;
  onPress: () => void;
  children: ReactNode;
}
function Bar(props: BarProps) {
  const { side, shape, style, label, tip, isPulled, data, move, onPress, children } = props;
  // The button would keep the pointer to itself, so the pull comes first. The button then takes no
  // part, and what is left is a click, which also follows a pull and then means nothing
  const pulled = useRef(0);
  const { onPointerDown, ...rest } = usePull({
    ...(move ?? NOTHING),
    onMove: (px) => {
      pulled.current += px;
      move?.onMove(px);
    },
  });
  const pull = {
    ...rest,
    onPointerDownCapture: (e: Parameters<NonNullable<typeof onPointerDown>>[0]) => {
      pulled.current = 0;
      onPointerDown?.(e);
    },
    onClickCapture: (e: MouseEvent<HTMLDivElement>) => {
      // Without a pointer, as by a screen reader, the button hears of it itself
      if (e.detail === 0 || Math.abs(pulled.current) >= 4) return;
      e.stopPropagation();
      // So that a dialog knows where to go back to
      e.currentTarget.querySelector("button")?.focus();
      onPress();
    },
  };
  return (
    <div className="bar-place" data-side={side ?? undefined} style={style} {...(move ? pull : {})}>
      {/* Not while it is pulled along: the tip would stay behind */}
      <TooltipTrigger delay={600} closeDelay={100} isDisabled={isPulled}>
        <AriaButton
          className="bar"
          aria-label={label}
          data-shape={shape}
          data-category={data.category}
          data-critical={data.critical || undefined}
          data-tried={data.tried || undefined}
          onPress={onPress}
        >
          {side ? children : <span className="bar-face" />}
        </AriaButton>
        <Tooltip className="tip" placement="top" offset={6}>
          {tip}
        </Tooltip>
      </TooltipTrigger>
    </div>
  );
}

function Handle({ style, ...moves }: Moves & { style: React.CSSProperties }) {
  return <span className="bar-handle" aria-hidden="true" style={style} {...usePull(moves)} />;
}
