import type { ReactNode } from "react";
import {
  DropZone,
  type FileDropItem,
  isFileDropItem,
  Label,
  ProgressBar,
} from "react-aria-components";

interface ProgressProps {
  label: string;
  /** From 0 to 100. */
  value: number;
}

/** How far something is: a line that fills, always with its number. */
export function Progress({ label, value }: ProgressProps) {
  return (
    <ProgressBar className="progress-line" value={value}>
      {({ percentage, valueText }) => (
        <>
          <Label className="visually-hidden">{label}</Label>
          <span className="progress-track">
            <span className="progress-fill" style={{ width: `${percentage}%` }} />
          </span>
          <span className="progress-value">{valueText}</span>
        </>
      )}
    </ProgressBar>
  );
}

interface DropAreaProps {
  label: string;
  isDisabled?: boolean;
  /** What was dropped or pasted, and how many of them were folders. */
  onFiles: (files: File[], folders: number) => void;
  children: ReactNode;
}

/** Files can be dropped anywhere on it. There must be a button for the same, too. */
export function DropArea({ label, isDisabled = false, onFiles, children }: DropAreaProps) {
  return (
    <DropZone
      className="drop-area"
      aria-label={label}
      isDisabled={isDisabled}
      getDropOperation={(types) => (types.has("text/plain") ? "cancel" : "copy")}
      onDrop={(e) => {
        const files = e.items.filter((i): i is FileDropItem => isFileDropItem(i));
        const folders = e.items.filter((i) => i.kind === "directory").length;
        void Promise.all(files.map((f) => f.getFile())).then((all) => onFiles(all, folders));
      }}
    >
      {children}
    </DropZone>
  );
}
