/** The files on their way, on every page, so nobody has to wait where they began. */
import { Button, FileButton, Progress } from "@stratum/ui";
import { useEffect } from "react";
import { saySize } from "./file-words.ts";
import {
  cancel,
  chooseAgain,
  dismiss,
  findUnfinished,
  goOn,
  type Job,
  useUploads,
} from "./uploads.ts";

const SAYS: Record<Job["state"], string> = {
  waiting: "Waiting for its turn",
  sending: "Uploading",
  finishing: "Almost there",
  done: "Uploaded. It opens once it is checked",
  stopped: "Stopped",
  failed: "Not uploaded",
  unnamed: "Not finished. Choose the same file to go on",
};

export function Uploads({ org }: { org: string }) {
  const jobs = useUploads().filter((j) => j.org === org);
  useEffect(() => void findUnfinished(org), [org]);
  if (jobs.length === 0) return null;
  return (
    <section className="tray" aria-label="Uploads">
      <h2 className="rail-title">Uploads</h2>
      <ul>
        {jobs.map((j) => (
          <OneUpload key={j.key} job={j} />
        ))}
      </ul>
    </section>
  );
}

function OneUpload({ job }: { job: Job }) {
  const { key, name, size, sent, state, problem } = job;
  return (
    <li>
      <p className="tray-name" title={name}>
        {name}
      </p>
      {state !== "done" && state !== "failed" && (
        <Progress label={`${name}, sent`} value={size ? Math.floor((sent / size) * 100) : 0} />
      )}
      <p className="quiet" role="status">
        {problem ?? SAYS[state]}
        {state === "sending" && `, ${saySize(size)}`}
      </p>
      {state !== "done" && (
        <div className="row">
          {state === "stopped" && (
            <Button
              kind="quiet"
              aria-label={`Go on with ${name}`}
              tip="Sends only what has not arrived yet"
              onPress={() => goOn(key)}
            >
              Go on
            </Button>
          )}
          {state === "unnamed" && (
            <FileButton
              kind="quiet"
              tip="What was sent before is kept, so only the rest is sent"
              onPick={(file) => chooseAgain(key, file)}
            >
              Choose file
            </FileButton>
          )}
          {state === "failed" ? (
            <Button kind="quiet" aria-label={`Close ${name}`} onPress={() => dismiss(key)}>
              Close
            </Button>
          ) : (
            <Button
              kind="quiet"
              aria-label={`Cancel the upload of ${name}`}
              tip="Stops it, and erases what was sent so far"
              onPress={() => void cancel(key)}
            >
              Cancel
            </Button>
          )}
        </div>
      )}
    </li>
  );
}
