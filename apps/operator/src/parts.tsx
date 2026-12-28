import { ApiError } from "@stratum/api-client";
import { Area, Button, Dialog, Notice } from "@stratum/ui";
import { Glyph } from "@stratum/ui/art";
import { NoPasskey } from "@stratum/ui/passkey";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { leave } from "./data.ts";

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setProblem(null);
    try {
      await action();
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.code === "sign_in_required") leave();
      const known = e instanceof ApiError || e instanceof NoPasskey;
      setProblem(known ? e.message : "The server did not answer. Try again");
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, problem, run };
}

export function Problem({ children }: { children: string | null }) {
  return (
    children && (
      <Notice tone="problem">
        <p>{children}</p>
      </Notice>
    )
  );
}

/** A page of its own, before you are inside. */
export function Plate({ title, children }: { title: string; children: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  return (
    <main className="alone">
      <title>{`${title} · Stratum operators`}</title>
      <div className="plate">
        <p className="title-block">Stratum operators</p>
        <div className="plate-body">
          <span className="plate-tile" aria-hidden="true">
            <Glyph name="api-keys" size={20} />
          </span>
          <h1 ref={heading} tabIndex={-1}>
            {title}
          </h1>
          {children}
        </div>
      </div>
    </main>
  );
}

interface PageProps {
  title: string;
  /** Beside the title: what state it is in. */
  mark?: ReactNode;
  children: ReactNode;
}

export function Page({ title, mark, children }: PageProps) {
  return (
    <section className="sheet" aria-labelledby="page-title">
      <title>{`${title} · Stratum operators`}</title>
      <header className="sheet-head">
        <h1 id="page-title">{title}</h1>
        {mark}
      </header>
      {children}
    </section>
  );
}

export function Section({
  title,
  tone,
  children,
}: {
  title: string;
  tone?: "danger" | undefined;
  children: ReactNode;
}) {
  return (
    <section className="section pane" data-tone={tone} aria-label={title}>
      <h2>{title}</h2>
      <div className="section-body">{children}</div>
    </section>
  );
}

const moment = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
export const when = (at: string) => <time dateTime={at}>{moment.format(new Date(at))}</time>;

export const SHORTEST = 10;

interface BecauseProps {
  title: string;
  button: string;
  /** Asks for words to its owners as well, and says where they go. */
  tell?: string;
  isOpen: boolean;
  onClose: () => void;
  onSure: (reason: string, tell: string) => Promise<unknown>;
  children?: ReactNode;
}

/** Nothing is done here without saying why. */
export function Because(props: BecauseProps) {
  const { title, button, tell: tellHint, isOpen, onClose, onSure, children } = props;
  const [reason, setReason] = useState("");
  const [tell, setTell] = useState("");
  const { busy, problem, run } = useAction();
  const said = (s: string) => s.trim().length >= SHORTEST;
  return (
    <Dialog title={title} isOpen={isOpen} onClose={onClose}>
      {children}
      {tellHint && (
        <Area
          label="Tell its owners"
          value={tell}
          onChange={setTell}
          maxLength={1000}
          rows={3}
          hint={tellHint}
        />
      )}
      <Area
        label="Reason"
        value={reason}
        onChange={setReason}
        maxLength={500}
        rows={2}
        hint="For our own log. The customer does not see it"
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button
          kind="primary"
          isDisabled={busy || !said(reason) || (tellHint !== undefined && !said(tell))}
          onPress={() =>
            void run(() => onSure(reason, tell)).then((ok) => {
              if (!ok) return;
              setReason("");
              setTell("");
              onClose();
            })
          }
        >
          {button}
        </Button>
        <Button kind="quiet" onPress={onClose}>
          Cancel
        </Button>
      </div>
    </Dialog>
  );
}
