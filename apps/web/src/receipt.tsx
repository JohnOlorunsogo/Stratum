/** The receipt of an expense, sent while the rest is still being typed. */
import type { ExpenseView } from "@stratum/api-client";
import { Button, FileButton, Progress } from "@stratum/ui";
import { useState } from "react";
import { Cancelled, words } from "./action.ts";
import { Problem } from "./parts.tsx";
import { cancel, goOn, uploadOne, useUploads } from "./uploads.ts";

export type Attached = Pick<NonNullable<ExpenseView["receipt"]>, "id" | "name">;

interface ReceiptOfProps {
  org: string;
  project: string;
  receipt: Attached | null;
  onChange: (receipt: Attached | null) => void;
  /** Whether one is on its way, so saving now would leave it out. */
  onWaiting: (waiting: boolean) => void;
}

export function ReceiptOf({ org, project, receipt, onChange, onWaiting }: ReceiptOfProps) {
  const [key, setKey] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const job = useUploads().find((j) => j.key === key);
  const send = (file: File) => {
    setProblem(null);
    onWaiting(true);
    const sent = uploadOne(org, project, { project_id: project, purpose: "receipt" }, file);
    setKey(sent.key);
    sent.made
      .then((made) => onChange({ id: made.id, name: made.name }))
      .catch((e: unknown) => {
        if (!(e instanceof Cancelled)) setProblem(words(e));
      })
      .finally(() => {
        setKey(null);
        onWaiting(false);
      });
  };
  return (
    <fieldset className="contact">
      <legend>Receipt</legend>
      {job && job.state !== "done" ? (
        <>
          <p className="tray-name">{job.name}</p>
          <Progress
            label="Receipt, sent"
            value={job.size ? Math.floor((job.sent / job.size) * 100) : 0}
          />
          <Problem>{job.problem}</Problem>
          <div className="row">
            {job.state === "stopped" && (
              <Button
                tip="Sends the rest. What arrived already stays"
                onPress={() => goOn(job.key)}
              >
                Go on
              </Button>
            )}
            <Button kind="quiet" onPress={() => void cancel(job.key)}>
              Cancel the upload
            </Button>
          </div>
        </>
      ) : (
        <div className="row">
          {receipt && <span className="tray-name">{receipt.name}</span>}
          <FileButton tip="It is sent at once, while you fill in the rest" onPick={send}>
            {receipt ? "Replace receipt" : "Add receipt"}
          </FileButton>
          {receipt && (
            <Button
              kind="quiet"
              tip="The expense has no receipt once you save it"
              onPress={() => onChange(null)}
            >
              Take off
            </Button>
          )}
        </div>
      )}
      <Problem>{problem}</Problem>
    </fieldset>
  );
}
