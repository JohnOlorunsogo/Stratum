import { type ReactNode, useEffect, useState } from "react";
import {
  Input as AriaInput,
  Button,
  Checkbox,
  FieldError,
  ListBox,
  ListBoxItem,
  Popover,
  SearchField,
  Select,
  SelectValue,
  Text,
  TextArea,
  TextField,
} from "react-aria-components";
import { Glyph } from "./art/glyphs.tsx";
import { FieldLabel, Help } from "./tip.tsx";

interface FieldProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  onCommit?: () => void;
  type?: "text" | "email" | "password";
  autoComplete?: string;
  isRequired?: boolean;
  isDisabled?: boolean;
  maxLength?: number;
  error?: string | null;
  hint?: string;
  /** What it means or changes, behind a question mark beside the label. */
  help?: string;
  /** For codes: a number pad on phones, and wide digits that are easy to compare. */
  isCode?: boolean;
  /** Shows the search glyph inside the field and marks it for filter bars. */
  isSearch?: boolean;
  autoFocus?: boolean;
}

export function Input({ className, ...props }: React.ComponentProps<typeof AriaInput>) {
  return <AriaInput {...props} className={`input ${className ?? ""}`} />;
}

export function Field(all: FieldProps) {
  const { label, onCommit, error, maxLength, hint, help, isCode, isSearch, ...props } = all;
  const input = (
    <Input
      className={isCode ? "code" : ""}
      onBlur={onCommit}
      onKeyDown={(e) => {
        if (e.key === "Enter" && onCommit) e.currentTarget.blur();
      }}
    />
  );
  return (
    <TextField
      {...props}
      className={isSearch ? "field field-search" : "field"}
      isInvalid={Boolean(error)}
      {...(maxLength ? { maxLength } : {})}
    >
      <FieldLabel help={help}>{label}</FieldLabel>
      {isSearch ? (
        <span className="input-lead">
          <Glyph name="search" size={16} />
          {input}
        </span>
      ) : (
        input
      )}
      {hint && (
        <Text slot="description" className="field-hint">
          {hint}
        </Text>
      )}
      <FieldError className="field-error">{error}</FieldError>
    </TextField>
  );
}

interface SearchInputProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  maxLength?: number;
  inputRef?: React.Ref<HTMLInputElement>;
  /** What it means or changes, behind a question mark beside the label. */
  help?: string;
}

/** Escape empties it. */
export function SearchInput({ label, maxLength, inputRef, help, ...props }: SearchInputProps) {
  return (
    <SearchField {...props} {...(maxLength ? { maxLength } : {})} className="field field-search">
      <FieldLabel help={help}>{label}</FieldLabel>
      <span className="input-lead">
        <Glyph name="search" size={18} />
        <Input ref={inputRef ?? null} />
      </span>
    </SearchField>
  );
}

interface AreaProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  maxLength?: number;
  hint?: string;
  /** What it means or changes, behind a question mark beside the label. */
  help?: string;
  isRequired?: boolean;
  isDisabled?: boolean;
  rows?: number;
  /** On leaving the box. */
  onCommit?: () => void;
}

/** A few lines of plain text. */
export function Area(all: AreaProps) {
  const { label, rows = 4, hint, help, maxLength, onCommit, ...props } = all;
  return (
    <TextField
      {...props}
      className="field"
      {...(maxLength ? { maxLength } : {})}
      {...(onCommit ? { onBlur: onCommit } : {})}
    >
      <FieldLabel help={help}>{label}</FieldLabel>
      <TextArea className="input" rows={rows} />
      {hint && (
        <Text slot="description" className="field-hint">
          {hint}
        </Text>
      )}
    </TextField>
  );
}

interface CheckProps {
  isSelected: boolean;
  onChange: (value: boolean) => void;
  isDisabled?: boolean;
  /** What ticking it means, behind a question mark after its words. */
  help?: string;
  children: ReactNode;
}

const Mark = () => (
  <span className="check-box">
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
      <path
        className="mark-all"
        d="M2.5 6.3 5 8.8l4.5-5.3"
        stroke="currentColor"
        strokeWidth="1.8"
      />
      <path className="mark-some" d="M2.5 6h7" stroke="currentColor" strokeWidth="1.8" />
    </svg>
  </span>
);

/** Ticks a row of a table, or in its head all of them. The table gives it its name. */
export function Tick() {
  return (
    <Checkbox slot="selection" className="check">
      <Mark />
    </Checkbox>
  );
}

export function Check({ children, help, ...props }: CheckProps) {
  const check = (
    <Checkbox {...props} className="check">
      <Mark />
      <span>{children}</span>
    </Checkbox>
  );
  if (!help) return check;
  return (
    <div className="check-helped">
      {check}
      <Help>{help}</Help>
    </div>
  );
}

interface DateProps {
  label: string;
  value: string | null;
  onChange: (value: string | null) => void;
  isDisabled?: boolean;
  /** What it means or changes, behind a question mark beside the label. */
  help?: string;
}

/** A calendar date with no time zone, as the API stores it. */
export function DateInput({ label, value, onChange, isDisabled, help }: DateProps) {
  const [typed, setTyped] = useState(value ?? "");
  useEffect(() => setTyped(value ?? ""), [value]);
  return (
    <TextField className="field" isDisabled={isDisabled ?? false}>
      <FieldLabel help={help}>{label}</FieldLabel>
      <Input
        type="date"
        value={typed}
        onChange={(e) => {
          const next = e.target.value;
          setTyped(next);
          // While a year is being typed, 2026 passes through 0002, 0020 and 0202
          if (!next.startsWith("0")) onChange(next || null);
        }}
      />
    </TextField>
  );
}

interface TimeProps {
  label: string;
  /** Such as 08:30. */
  value: string;
  onChange: (value: string) => void;
  /** What it means or changes, behind a question mark beside the label. */
  help?: string;
}

/** A time of day, on whatever clock the label says. */
export function TimeInput({ label, value, onChange, help }: TimeProps) {
  return (
    <TextField className="field">
      <FieldLabel help={help}>{label}</FieldLabel>
      {/* While one half is being typed it holds nothing */}
      <Input
        type="time"
        value={value}
        onChange={(e) => e.target.value && onChange(e.target.value)}
      />
    </TextField>
  );
}

export interface Choice<K extends string> {
  id: K;
  text: string;
  /** Other words that lead to it, where one types to find it. */
  also?: string;
  content?: ReactNode;
}

interface PickProps<K extends string> {
  label: string;
  value: K | null;
  choices: Choice<K>[];
  onChange: (value: K) => void;
  isDisabled?: boolean;
  hint?: string;
  /** What it means or changes, behind a question mark beside the label. */
  help?: string;
}

export function Pick<K extends string>(props: PickProps<K>) {
  const { label, value, choices, onChange, isDisabled, hint, help } = props;
  return (
    <Select
      className="field"
      value={value}
      onChange={(key) => onChange(key as K)}
      isDisabled={isDisabled ?? false}
    >
      <FieldLabel help={help}>{label}</FieldLabel>
      <Button className="input select-trigger">
        <SelectValue className="chosen" />
      </Button>
      {hint && (
        <Text slot="description" className="field-hint">
          {hint}
        </Text>
      )}
      <Popover className="menu" offset={4}>
        <ListBox items={choices}>
          {(c) => (
            <ListBoxItem id={c.id} textValue={c.text} className="option">
              {c.content ?? c.text}
            </ListBoxItem>
          )}
        </ListBox>
      </Popover>
    </Select>
  );
}
