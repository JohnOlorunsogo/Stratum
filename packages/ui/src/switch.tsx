import { type ReactNode, useId } from "react";
import { Switch as AriaSwitch, ToggleButton, ToggleButtonGroup } from "react-aria-components";

interface SwitchProps {
  label: string;
  about?: string;
  /** A small drawing before the words. */
  art?: ReactNode;
  isSelected: boolean;
  isDisabled?: boolean;
  onChange: (on: boolean) => void;
}

/** For what takes hold at once. What waits for a Save button is a `Check`. */
export function Switch({ label, about, art, ...props }: SwitchProps) {
  const id = useId();
  return (
    <AriaSwitch
      {...props}
      className="switch"
      aria-label={label}
      {...(about ? { "aria-describedby": id } : {})}
    >
      {art && <span aria-hidden="true">{art}</span>}
      <span className="switch-words">
        <span className="switch-name">{label}</span>
        {about && (
          <span className="field-hint" id={id}>
            {about}
          </span>
        )}
      </span>
      <span className="switch-track" />
    </AriaSwitch>
  );
}

interface SegmentsProps<K extends string> {
  label: string;
  value: K;
  choices: { id: K; text: string }[];
  onChange: (value: K) => void;
}

/** Two to four short choices, all in sight. More of them, or longer ones, go in a `Pick`. */
export function Segments<K extends string>(props: SegmentsProps<K>) {
  const { label, value, choices, onChange } = props;
  return (
    <ToggleButtonGroup
      className="segments"
      aria-label={label}
      selectionMode="single"
      disallowEmptySelection
      selectedKeys={[value]}
      onSelectionChange={(keys) => {
        for (const key of keys) onChange(key as K);
      }}
    >
      {choices.map((c) => (
        <ToggleButton key={c.id} id={c.id} className="segment">
          {c.text}
        </ToggleButton>
      ))}
    </ToggleButtonGroup>
  );
}
