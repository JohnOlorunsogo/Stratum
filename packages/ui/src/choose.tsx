import { useState } from "react";
import {
  Autocomplete,
  Button,
  ComboBox,
  Label,
  ListBox,
  ListBoxItem,
  Popover,
  SearchField,
  Text,
  useFilter,
} from "react-aria-components";
import type { Choice } from "./fields.tsx";
import { Input } from "./fields.tsx";

interface FindProps<K extends string> {
  label: string;
  value: K | null;
  choices: Choice<K>[];
  onChange: (value: K | null) => void;
  hint?: string;
  isDisabled?: boolean;
}

/** One out of a long list, by typing part of its name. The list opens on typing, not on focus:
 * reaching a field further down scrolls the page, and a scroll closes an open list. */
export function Find<K extends string>(props: FindProps<K>) {
  const { label, value, choices, onChange, hint, isDisabled } = props;
  return (
    <ComboBox
      className="field"
      value={value}
      onChange={(key) => onChange(key as K | null)}
      defaultItems={choices}
      isDisabled={isDisabled ?? false}
      allowsEmptyCollection
    >
      <Label>{label}</Label>
      <div className="find">
        <Input />
        <Button className="find-open" aria-label={`Show ${label.toLowerCase()} choices`} />
      </div>
      {hint && (
        <Text slot="description" className="field-hint">
          {hint}
        </Text>
      )}
      <Popover className="menu menu-long" offset={4}>
        <ListBox<Choice<K>> renderEmptyState={() => <p className="menu-empty">No match</p>}>
          {(c) => (
            <ListBoxItem id={c.id} textValue={c.text} className="option">
              {c.content ?? c.text}
            </ListBoxItem>
          )}
        </ListBox>
      </Popover>
    </ComboBox>
  );
}

interface PickManyProps<K extends string> {
  label: string;
  value: K[];
  choices: Choice<K>[];
  onChange: (value: K[]) => void;
}

/** Several out of a long list. Typing narrows it, and what is chosen stays chosen. */
export function PickMany<K extends string>({ label, value, choices, onChange }: PickManyProps<K>) {
  const { contains } = useFilter({ sensitivity: "base" });
  const [typed, setTyped] = useState("");
  const chosen = new Set<string>(value);
  return (
    <div className="field pick-many">
      <Autocomplete filter={contains} inputValue={typed} onInputChange={setTyped}>
        <SearchField className="field">
          <Label>
            {label} <span className="count">{value.length} chosen</span>
          </Label>
          <Input placeholder="Type a name" />
        </SearchField>
        <ListBox
          aria-label={label}
          className="many"
          items={choices}
          selectionMode="multiple"
          selectedKeys={chosen}
          onSelectionChange={(keys) => {
            if (keys !== "all") onChange([...keys] as K[]);
          }}
          renderEmptyState={() => <p className="menu-empty">No match</p>}
        >
          {(c) => (
            <ListBoxItem id={c.id} textValue={c.text} className="option">
              <span className="check-box">
                <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
                  <path d="M2.5 6.3 5 8.8l4.5-5.3" stroke="currentColor" strokeWidth="1.8" />
                </svg>
              </span>
              {c.content ?? c.text}
            </ListBoxItem>
          )}
        </ListBox>
      </Autocomplete>
    </div>
  );
}
