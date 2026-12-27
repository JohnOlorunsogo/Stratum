import type { ReactNode } from "react";
import {
  Button as AriaButton,
  type ButtonProps as AriaProps,
  FileTrigger,
} from "react-aria-components";

export interface ButtonProps extends Omit<AriaProps, "className" | "style"> {
  kind?: "primary" | "plain" | "quiet";
}

export function Button({ kind = "plain", ...props }: ButtonProps) {
  return <AriaButton {...props} className="button" data-kind={kind} />;
}

interface FileButtonProps {
  /** Any kind when left out. */
  accept?: string[];
  kind?: ButtonProps["kind"];
  isDisabled?: boolean;
  onPick: (file: File) => void;
  /** Several at once. Then `onPick` is called for each. */
  many?: boolean;
  children: ReactNode;
}

export function FileButton({ accept, kind, isDisabled, onPick, many, children }: FileButtonProps) {
  return (
    <FileTrigger
      {...(accept ? { acceptedFileTypes: accept } : {})}
      allowsMultiple={many ?? false}
      onSelect={(files) => {
        for (const file of files ?? []) onPick(file);
      }}
    >
      <Button kind={kind ?? "plain"} isDisabled={isDisabled ?? false}>
        {children}
      </Button>
    </FileTrigger>
  );
}
