import type { ReactNode } from "react";
import {
  Input as AriaInput,
  Button,
  FieldError,
  Label,
  ListBox,
  ListBoxItem,
  Popover,
  Select,
  SelectValue,
  TextField,
} from "react-aria-components";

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
}

export function Input({ className, ...props }: React.ComponentProps<typeof AriaInput>) {
  return <AriaInput {...props} className={`input ${className ?? ""}`} />;
}

export function Field({ label, onCommit, error, maxLength, ...props }: FieldProps) {
  return (
    <TextField
      {...props}
      className="field"
      isInvalid={Boolean(error)}
      {...(maxLength ? { maxLength } : {})}
    >
      <Label>{label}</Label>
      <Input
        onBlur={onCommit}
        onKeyDown={(e) => {
          if (e.key === "Enter" && onCommit) e.currentTarget.blur();
        }}
      />
      <FieldError className="field-error">{error}</FieldError>
    </TextField>
  );
}

interface DateProps {
  label: string;
  value: string | null;
  onChange: (value: string | null) => void;
  isDisabled?: boolean;
}

/** A calendar date with no time zone, as the API stores it. */
export function DateInput({ label, value, onChange, isDisabled }: DateProps) {
  return (
    <TextField className="field" isDisabled={isDisabled ?? false}>
      <Label>{label}</Label>
      <Input type="date" value={value ?? ""} onChange={(e) => onChange(e.target.value || null)} />
    </TextField>
  );
}

export interface Choice<K extends string> {
  id: K;
  text: string;
  content?: ReactNode;
}

interface PickProps<K extends string> {
  label: string;
  value: K | null;
  choices: Choice<K>[];
  onChange: (value: K) => void;
  isDisabled?: boolean;
}

export function Pick<K extends string>(props: PickProps<K>) {
  const { label, value, choices, onChange, isDisabled } = props;
  return (
    <Select
      className="field"
      value={value}
      onChange={(key) => onChange(key as K)}
      isDisabled={isDisabled ?? false}
    >
      <Label>{label}</Label>
      <Button className="input select-trigger">
        <SelectValue />
      </Button>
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
