import { useEffect, useState } from "react";
import {
  Autocomplete,
  Button,
  ComboBox,
  ListBox,
  ListBoxItem,
  ListLayout,
  Popover,
  SearchField,
  Select,
  SelectValue,
  Text,
  useFilter,
  Virtualizer,
} from "react-aria-components";
import type { Choice } from "./fields.tsx";
import { Input } from "./fields.tsx";
import { FieldLabel } from "./tip.tsx";

/** From here on, only the choices in view are drawn. */
const MANY = 200;

interface FindProps<K extends string> {
  label: string;
  value: K | null;
  choices: Choice<K>[];
  onChange: (value: K | null) => void;
  hint?: string;
  /** What it means or changes, behind a question mark beside the label. */
  help?: string;
  isDisabled?: boolean;
}

/** One out of a long list, by typing part of its name. The list opens on typing, not on focus:
 * reaching a field further down scrolls the page, and a scroll closes an open list. */
export function Find<K extends string>(props: FindProps<K>) {
  const { label, value, choices, onChange, hint, help, isDisabled } = props;
  const { contains } = useFilter({ sensitivity: "base" });
  // The list only knows the text of each, and two may share one
  const also = new Map<string, string>();
  for (const c of choices) if (c.also) also.set(c.text, `${also.get(c.text) ?? ""} ${c.also}`);
  const list = (
    <ListBox<Choice<K>> renderEmptyState={() => <p className="menu-empty">No match</p>}>
      {(c) => (
        <ListBoxItem id={c.id} textValue={c.text} className="option">
          {c.content ?? c.text}
        </ListBoxItem>
      )}
    </ListBox>
  );
  return (
    <ComboBox
      className="field"
      value={value}
      onChange={(key) => onChange(key as K | null)}
      defaultItems={choices}
      defaultFilter={(text, typed) => {
        const all = `${text} ${also.get(text) ?? ""}`;
        return typed.split(/\s+/).every((word) => contains(all, word));
      }}
      isDisabled={isDisabled ?? false}
      allowsEmptyCollection
    >
      <FieldLabel help={help}>{label}</FieldLabel>
      <div className="find">
        <Input />
        <Button className="find-open" aria-label={`Show ${label.toLowerCase()} choices`} />
      </div>
      {hint && (
        <Text slot="description" className="field-hint">
          {hint}
        </Text>
      )}
      <Popover className="menu menu-long" data-many={choices.length > MANY || undefined} offset={4}>
        {choices.length > MANY ? (
          <Virtualizer layout={ListLayout} layoutOptions={{ rowSize: 32 }}>
            {list}
          </Virtualizer>
        ) : (
          list
        )}
      </Popover>
    </ComboBox>
  );
}

interface PickManyProps<K extends string> {
  label: string;
  value: K[];
  choices: Choice<K>[];
  onChange: (value: K[]) => void;
  /** What it means or changes, behind a question mark beside the label. */
  help?: string;
}

/** Several out of a long list. Typing narrows it, and what is chosen stays chosen. */
export function PickMany<K extends string>(props: PickManyProps<K>) {
  const { label, value, choices, onChange, help } = props;
  const { contains } = useFilter({ sensitivity: "base" });
  const [typed, setTyped] = useState("");
  const chosen = new Set<string>(value);
  return (
    <div className="field pick-many">
      <Autocomplete filter={contains} inputValue={typed} onInputChange={setTyped}>
        <SearchField className="field">
          <FieldLabel help={help}>
            {label} <span className="count">{value.length} chosen</span>
          </FieldLabel>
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

interface PickSomeProps<K extends string> extends PickManyProps<K> {
  /** Shown when nothing is chosen. */
  none: string;
  isDisabled?: boolean;
}

/** Several out of a list that opens on demand. Reports once, when the list closes. */
export function PickSome<K extends string>(props: PickSomeProps<K>) {
  const { label, value, choices, onChange, none, isDisabled, help } = props;
  const { contains } = useFilter({ sensitivity: "base" });
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(value);
  const saved = value.join();
  useEffect(() => {
    if (!open) setDraft(value);
  }, [saved, open]);
  const names = choices.filter((c) => draft.includes(c.id)).map((c) => c.text);
  return (
    <Select
      className="field"
      selectionMode="multiple"
      value={draft}
      onChange={(keys) => setDraft(keys as K[])}
      onOpenChange={(now) => {
        setOpen(now);
        if (!now && [...draft].sort().join() !== [...value].sort().join()) onChange(draft);
      }}
      isDisabled={isDisabled ?? false}
    >
      <FieldLabel help={help}>{label}</FieldLabel>
      <Button className="input select-trigger">
        <SelectValue className="chosen">{() => names.join(", ") || none}</SelectValue>
      </Button>
      <Popover className="menu menu-long" offset={4}>
        <Autocomplete filter={contains}>
          {choices.length > 8 && (
            <SearchField aria-label={`Find in ${label.toLowerCase()}`} className="menu-find">
              <Input placeholder="Type a name" />
            </SearchField>
          )}
          <ListBox items={choices} renderEmptyState={() => <p className="menu-empty">No match</p>}>
            {(c) => (
              <ListBoxItem id={c.id} textValue={c.text} className="option">
                <span className="check-box">
                  <Tick />
                </span>
                {c.content ?? c.text}
              </ListBoxItem>
            )}
          </ListBox>
        </Autocomplete>
      </Popover>
    </Select>
  );
}

const Tick = () => (
  <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
    <path d="M2.5 6.3 5 8.8l4.5-5.3" stroke="currentColor" strokeWidth="1.8" />
  </svg>
);
