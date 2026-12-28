/** Inputs of the task panel that save by themselves. */
import type { Person, Task, TaskChange } from "@stratum/api-client";
import { type Choice, Field } from "@stratum/ui";
import { useEffect, useRef, useState } from "react";

/** True once saved. `from` is the task as it was when the person began. */
export type Save = (from: Task, change: TaskChange) => Promise<boolean>;

interface TypedProps<V> {
  label: string;
  hint?: string;
  /** What it means or changes, behind a question mark beside the label. */
  help?: string;
  /** Beside something unreadable. */
  wants?: string;
  maxLength: number;
  task: Task;
  value: V | null;
  /** Undefined when it makes no sense. */
  read: (typed: string) => V | null | undefined;
  say: (value: V) => string;
  isDisabled: boolean;
  save: (from: Task, value: V | null) => void;
}

/** A value that is typed, and saved on leaving the box. */
export function Typed<V extends string | number>(props: TypedProps<V>) {
  const { label, hint, help, wants, maxLength, task, value, read, say, isDisabled, save } = props;
  const now = value === null ? "" : say(value);
  const [typed, setTyped] = useState(now);
  // The task as it was when typing began. Saving against a newer one would hide a conflict
  const base = useRef<{ task: Task; value: V | null } | null>(null);
  useEffect(() => {
    if (!base.current) setTyped(now);
  }, [now]);
  const wanted = read(typed);
  return (
    <Field
      label={label}
      {...(hint ? { hint } : {})}
      {...(help ? { help } : {})}
      value={typed}
      onChange={(v) => {
        base.current ??= { task, value };
        setTyped(v);
      }}
      onCommit={() => {
        const from = base.current;
        // Something unreadable stays, with the reason beside it
        if (!from || wanted === undefined) return;
        base.current = null;
        if (wanted === from.value) return setTyped(now);
        setTyped(wanted === null ? "" : say(wanted));
        save(from.task, wanted);
      }}
      error={wanted === undefined ? (wants ?? "This cannot be read") : null}
      maxLength={maxLength}
      isDisabled={isDisabled}
    />
  );
}

/** Someone may still have a task after leaving the project. */
export function withFormer(
  people: Person[],
  ids: string[],
  nameOf: (id: string) => string,
): Choice<string>[] {
  const on = people.map((p) => ({ id: p.user_id, text: nameOf(p.user_id) }));
  const former = ids.filter((id) => !on.some((o) => o.id === id));
  return [...on, ...former.map((id) => ({ id, text: nameOf(id) }))];
}
