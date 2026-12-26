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
  accept: string[];
  isDisabled?: boolean;
  onPick: (file: File) => void;
  children: ReactNode;
}

export function FileButton({ accept, isDisabled, onPick, children }: FileButtonProps) {
  return (
    <FileTrigger
      acceptedFileTypes={accept}
      onSelect={(files) => {
        const file = files?.[0];
        if (file) onPick(file);
      }}
    >
      <Button isDisabled={isDisabled ?? false}>{children}</Button>
    </FileTrigger>
  );
}
