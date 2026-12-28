/** Asking the client to approve a milestone, or one version of a file. */
import { ApiError, data, newKey } from "@stratum/api-client";
import { Area, Button, DateInput, Dialog, Notice } from "@stratum/ui";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { reloadClientSide } from "./client-data.ts";
import { api } from "./data.ts";
import { Problem } from "./parts.tsx";

export type Asked = { task_id: string } | { file_id: string; file_version: number };

interface Props {
  org: string;
  project: string;
  what: Asked;
  /** Its name, with the version of a file. */
  name: string;
  isOpen: boolean;
  onClose: () => void;
}

export function AskApproval({ isOpen, onClose, ...rest }: Props) {
  return (
    <Dialog title="Ask the client to approve" isOpen={isOpen} onClose={onClose}>
      <Ask {...rest} onClose={onClose} />
    </Dialog>
  );
}

function Ask({ org, project, what, name, onClose }: Omit<Props, "isOpen">) {
  const [note, setNote] = useState("");
  const [by, setBy] = useState<string | null>(null);
  const [nobody, setNobody] = useState(false);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const body = { ...what, note: note.trim() || null, wanted_by: by };
      const said = JSON.stringify(body);
      if (attempt.current.what !== said) attempt.current = { what: said, key: newKey() };
      try {
        await data(
          api.POST("/v1/orgs/{org_id}/approvals", {
            params: {
              path: { org_id: org },
              header: { "idempotency-key": attempt.current.key },
            },
            body,
          }),
        );
      } catch (e) {
        setNobody(e instanceof ApiError && e.code === "no_clients");
        throw e;
      }
      await reloadClientSide(org, project);
      onClose();
    });
  };
  return (
    <form className="stack" onSubmit={submit}>
      <p>
        <strong>{name}</strong> becomes visible to every client on this project, and they get an
        email. The first of them to answer decides.
      </p>
      <Area
        label="Note to the client"
        hint="What they should look at. Leave it empty if the name says enough"
        value={note}
        onChange={setNote}
        maxLength={2000}
        rows={3}
      />
      <DateInput
        label="Answer wanted by"
        help="The client sees this day beside the question. No reminder is sent"
        value={by}
        onChange={setBy}
      />
      {nobody ? (
        <Notice tone="problem">
          <p>
            No client is on this project yet.{" "}
            <Link to="/o/$org/p/$project/client" params={{ org, project }}>
              Invite one first
            </Link>
            .
          </p>
        </Notice>
      ) : (
        <Problem>{problem}</Problem>
      )}
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy}>
          Ask for approval
        </Button>
        <Button kind="quiet" onPress={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
