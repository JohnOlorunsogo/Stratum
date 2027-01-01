import { Button, Dialog, Notice } from "@stratum/ui";
import { Core, hasScene, Mark, Scene, type SceneName } from "@stratum/ui/art";
import { createContext, type ReactNode, useEffect, useRef } from "react";
import { useAction } from "./action.ts";

/** Whether the page around it has its main part already. There is only ever one. */
export const InMain = createContext(false);

export function Problem({ children }: { children: string | null }) {
  return (
    children && (
      <Notice tone="problem">
        <p>{children}</p>
      </Notice>
    )
  );
}

interface EmptyProps {
  scene?: SceneName;
  title: string;
  children?: ReactNode;
}

/** A finished resting place when a list or search holds nothing yet. */
export function Empty({ scene, title, children }: EmptyProps) {
  const shown = scene && hasScene(scene) ? scene : undefined;
  return (
    <div className="empty-state">
      {shown && (
        <div className="empty-art" aria-hidden="true">
          <Scene name={shown} />
        </div>
      )}
      <h2>{title}</h2>
      {children && <div className="empty-words">{children}</div>}
    </div>
  );
}

export type PlateStage = "core" | "build" | "key" | "welcome";

interface PlateProps {
  title: string;
  /** Which sheet of how many, when there are several. */
  sheet?: [number, number];
  /** Off where the first field should take the focus instead. */
  announce?: boolean;
  stage?: PlateStage;
  scene?: SceneName;
  children: ReactNode;
}

/** A page of its own, before you are inside: form on the left, glass stage on the right. */
export function Plate({
  title,
  sheet,
  announce = true,
  stage = "core",
  scene,
  children,
}: PlateProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  const stageScene = `door-${stage}` as SceneName;
  const spotShown = scene && hasScene(scene) ? scene : undefined;
  // A new step is a new page to someone who cannot see it change
  useEffect(() => {
    if (announce) heading.current?.focus();
  }, [announce]);
  return (
    <main className="alone">
      <title>{`${title} · Stratum`}</title>
      <div className="alone-form">
        <div className="plate" data-solid={scene ? "" : undefined}>
          <p className="title-block">
            <span className="title-brand">
              <Mark size={26} />
              <span>Stratum</span>
            </span>
            {sheet && (
              <span className="code">
                Sheet {sheet[0]} of {sheet[1]}
              </span>
            )}
          </p>
          <div className="plate-body">
            {spotShown && (
              <div className="plate-scene" aria-hidden="true">
                <Scene name={spotShown} />
              </div>
            )}
            <h1 ref={heading} tabIndex={-1}>
              {title}
            </h1>
            {children}
          </div>
        </div>
      </div>
      <div className="plate-stage" aria-hidden="true">
        {hasScene(stageScene) ? <Scene name={stageScene} /> : <Core size={440} settle="sign-in" />}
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
  /** Solid ground when a spot illustration stands inside this section. */
  solid?: boolean;
  children: ReactNode;
}

export function Section({ title, about, solid, children }: SectionProps) {
  return (
    <section className="section" aria-label={title} data-solid={solid ? "" : undefined}>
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
