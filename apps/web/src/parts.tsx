import { Button, Dialog, Notice } from "@stratum/ui";
import { type ReactNode, useEffect, useRef } from "react";
import { useAction } from "./action.ts";

export function Problem({ children }: { children: string | null }) {
  return (
    children && (
      <Notice tone="problem">
        <p>{children}</p>
      </Notice>
    )
  );
}

interface PlateProps {
  title: string;
  /** Which sheet of how many, when there are several. */
  sheet?: [number, number];
  /** Off where the first field should take the focus instead. */
  announce?: boolean;
  children: ReactNode;
}

/** A page of its own, before you are inside: one drawing sheet with its title block. */
export function Plate({ title, sheet, announce = true, children }: PlateProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  // A new step is a new page to someone who cannot see it change
  useEffect(() => {
    if (announce) heading.current?.focus();
  }, [announce]);
  return (
    <main className="alone">
      <title>{`${title} · Stratum`}</title>
      <div className="plate">
        <p className="title-block">
          <span>Stratum</span>
          {sheet && (
            <span className="code">
              Sheet {sheet[0]} of {sheet[1]}
            </span>
          )}
        </p>
        <div className="plate-body">
          <h1 ref={heading} tabIndex={-1}>
            {title}
          </h1>
          {children}
        </div>
      </div>
    </main>
  );
}

/** A page inside an organization or account. */
export function Page({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="sheet" aria-labelledby="page-title">
      <title>{`${title} · Stratum`}</title>
      <header className="sheet-head">
        <h1 id="page-title">{title}</h1>
      </header>
      {children}
    </section>
  );
}

interface SectionProps {
  title: string;
  about?: ReactNode;
  children: ReactNode;
}

export function Section({ title, about, children }: SectionProps) {
  return (
    <section className="section" aria-label={title}>
      <div className="section-about">
        <h2>{title}</h2>
        {about && <p>{about}</p>}
      </div>
      <div className="section-body">{children}</div>
    </section>
  );
}

const moment = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
export const when = (at: string) => <time dateTime={at}>{moment.format(new Date(at))}</time>;

interface SureProps {
  title: string;
  /** What will happen, and what cannot be undone. */
  children: ReactNode;
  button: string;
  isOpen: boolean;
  onClose: () => void;
  onSure: () => Promise<unknown>;
}

/** Asks once more before something that is hard to take back. */
export function Sure({ title, children, button, isOpen, onClose, onSure }: SureProps) {
  const { busy, problem, run } = useAction();
  return (
    <Dialog title={title} isOpen={isOpen} onClose={onClose}>
      {children}
      <Problem>{problem}</Problem>
      <div className="row">
        <Button
          kind="primary"
          isDisabled={busy}
          onPress={() => void run(onSure).then((ok) => ok && onClose())}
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
