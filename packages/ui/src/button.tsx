import type { ReactNode } from "react";
import {
  Button as AriaButton,
  type ButtonProps as AriaProps,
  FileTrigger,
} from "react-aria-components";
import { Around } from "./tip.tsx";

export interface ButtonProps extends Omit<AriaProps, "className" | "style"> {
  kind?: "primary" | "plain" | "quiet";
  /** What it does beyond its own words. Always there or never: coming and going loses the focus. */
  tip?: string;
}

export function Button({ kind = "plain", tip, ...props }: ButtonProps) {
  const button = <AriaButton {...props} className="button" data-kind={kind} />;
  return tip ? <Around text={tip}>{button}</Around> : button;
}

interface FileButtonProps {
  /** Any kind when left out. */
  accept?: string[];
  kind?: ButtonProps["kind"];
  isDisabled?: boolean;
  onPick: (file: File) => void;
  /** Several at once. Then `onPick` is called for each. */
  many?: boolean;
  tip?: string;
  children: ReactNode;
}

export function FileButton(props: FileButtonProps) {
  const { accept, kind, isDisabled, onPick, many, tip, children } = props;
  return (
    <FileTrigger
      {...(accept ? { acceptedFileTypes: accept } : {})}
      allowsMultiple={many ?? false}
      onSelect={(files) => {
        for (const file of files ?? []) onPick(file);
      }}
    >
      <Button kind={kind ?? "plain"} isDisabled={isDisabled ?? false} {...(tip ? { tip } : {})}>
        {children}
      </Button>
    </FileTrigger>
  );
}
