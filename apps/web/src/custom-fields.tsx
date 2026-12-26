/** Fields that a project adds to its tasks: their values in the task panel, and in words. */
import type { CustomField, Person, Task } from "@stratum/api-client";
import { DateInput, Pick, safeLink } from "@stratum/ui";
import type { ReactNode } from "react";
import {
  CURRENCIES,
  currencyName,
  readMoney,
  readNumber,
  sayAmount,
  sayMoney,
  sayNumber,
} from "./numbers.ts";
import { onDay } from "./projects.tsx";
import { type Save, Typed, withFormer } from "./task-inputs.tsx";

/** The history keeps only this much of a field. */
type About = Pick_<CustomField, "name" | "kind" | "currency"> & Partial<CustomField>;
type Pick_<T, K extends keyof T> = { [P in K]: T[P] };

export function sayValue(field: About, value: unknown, nameOf: (id: string) => string): ReactNode {
  if (value === null || value === undefined) return "nothing";
  switch (field.kind) {
    case "number":
      return sayNumber(value as number);
    case "money":
      return sayMoney(value as number, field.currency ?? "XXX");
    case "date":
      return onDay(value as string);
    case "person":
      return nameOf(value as string);
    case "choice":
      // The history keeps the name with the id, because a choice can be gone by now
      return typeof value === "object"
        ? (value as { name: string }).name
        : (field.choices?.find((c) => c.id === value)?.name ?? "a choice");
    default:
      return String(value);
  }
}

const NONE = "none";

interface Props {
  fields: CustomField[];
  task: Task;
  people: Person[];
  nameOf: (id: string) => string;
  isDisabled: boolean;
  save: Save;
}

export function CustomFields({ fields, ...props }: Props) {
  return fields.map((f) => <Value key={f.id} field={f} {...props} />);
}

interface ValueProps extends Omit<Props, "fields"> {
  field: CustomField;
}

function Value({ field, task, people, nameOf, isDisabled, save }: ValueProps) {
  const now = task.custom[field.id] ?? null;
  const put = (from: Task, value: string | number | null) =>
    void save(from, { custom: { [field.id]: value } });
  const base = { label: field.name, task, isDisabled, save: put };
  const pick = { label: field.name, value: (now as string | null) ?? NONE, isDisabled };
  const picked = (id: string) => {
    const value = id === NONE ? null : id;
    if (value !== now) put(task, value);
  };
  switch (field.kind) {
    case "text":
      return (
        <Typed
          {...base}
          maxLength={2000}
          value={now as string | null}
          read={(typed) => typed.trim() || null}
          say={(v) => v}
        />
      );
    case "number":
      return (
        <Typed
          {...base}
          maxLength={40}
          wants="Write a number"
          value={now as number | null}
          read={readNumber}
          say={sayNumber}
        />
      );
    case "money": {
      const currency = field.currency ?? CURRENCIES[0]?.id ?? "EUR";
      return (
        <Typed
          {...base}
          maxLength={40}
          hint={currencyName(currency)}
          wants={`Write an amount, like ${sayAmount(125000, currency)}`}
          value={now as number | null}
          read={(typed) => readMoney(typed, currency)}
          say={(v) => sayAmount(v, currency)}
        />
      );
    }
    case "date":
      return (
        <DateInput
          label={field.name}
          value={now as string | null}
          onChange={(v) => put(task, v)}
          isDisabled={isDisabled}
        />
      );
    case "person":
      return (
        <Pick
          {...pick}
          choices={[
            { id: NONE, text: "Nobody" },
            ...withFormer(people, now ? [now as string] : [], nameOf),
          ]}
          onChange={picked}
        />
      );
    case "choice":
      return (
        <Pick
          {...pick}
          choices={[
            { id: NONE, text: "None" },
            ...field.choices.map((c) => ({ id: c.id, text: c.name })),
          ]}
          onChange={picked}
        />
      );
    case "link":
      return (
        <div>
          <Typed
            {...base}
            maxLength={2000}
            wants="Write a web address, like example.com/brief"
            value={now as string | null}
            read={readLink}
            say={(v) => v}
          />
          {safeLink(now) && (
            <a className="open-link" href={now} target="_blank" rel="noopener noreferrer nofollow">
              Open {field.name.toLowerCase()}
              <span className="visually-hidden"> in a new tab</span>
            </a>
          )}
        </div>
      );
  }
}

function readLink(typed: string): string | null | undefined {
  const text = typed.trim();
  if (!text) return null;
  const href = /^[a-z]+:/i.test(text) ? text : `https://${text}`;
  return safeLink(href) && !/\s/.test(href) ? href : undefined;
}
