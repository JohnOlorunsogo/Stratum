import { type ReactNode, useEffect, useRef, useState } from "react";

export type Category = "backlog" | "ready" | "active" | "done" | "cancelled";

const SHAPES: Record<Exclude<Category, "done">, ReactNode> = {
  backlog: <circle cx="7" cy="7" r="5.25" strokeDasharray="2 2.1" />,
  ready: <circle cx="7" cy="7" r="5.25" />,
  active: (
    <>
      <circle cx="7" cy="7" r="5.25" />
      <path d="M7 3.5a3.5 3.5 0 0 1 0 7z" fill="currentColor" stroke="none" />
    </>
  ),
  cancelled: (
    <>
      <circle cx="7" cy="7" r="5.25" />
      <path d="M4.5 9.5l5-5" />
    </>
  ),
};

export function StatusIcon({
  category,
  size = 14,
  solid,
}: {
  category: Category;
  size?: number;
  /** Fills open circles so a line behind the icon does not show through. */
  solid?: boolean;
}) {
  const prev = useRef(category);
  const [justDone, setJustDone] = useState(false);
  useEffect(() => {
    if (prev.current !== "done" && category === "done") setJustDone(true);
    else if (category !== "done") setJustDone(false);
    prev.current = category;
  }, [category]);

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 14 14"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      aria-hidden="true"
    >
      {solid && category !== "done" && (
        <circle cx="7" cy="7" r="5.25" fill="var(--pane-solid)" stroke="none" />
      )}
      {category === "done" ? (
        <>
          <circle cx="7" cy="7" r="6" fill="currentColor" stroke="none" />
          <path
            className="status-tick"
            data-just-done={justDone ? "" : undefined}
            pathLength={1}
            d="M4.3 7.2 6.2 9l3.5-3.8"
            stroke="var(--raised)"
            onAnimationEnd={() => setJustDone(false)}
          />
        </>
      ) : (
        SHAPES[category]
      )}
    </svg>
  );
}

export function StatusMark({ category, name }: { category: Category; name: string }) {
  return (
    <span className="status" data-category={category}>
      <StatusIcon category={category} />
      {name}
    </span>
  );
}

export type Health = "on_track" | "at_risk" | "off_track";

const HEALTH: Record<Health, { name: string; shape: ReactNode }> = {
  on_track: {
    name: "On track",
    shape: (
      <>
        <circle cx="7" cy="7" r="5.25" />
        <path d="M4.6 7.2 6.3 8.8l3.1-3.5" />
      </>
    ),
  },
  at_risk: {
    name: "At risk",
    shape: (
      <>
        <path d="M7 1.8l5.6 10.1H1.4z" strokeLinejoin="round" />
        <path d="M7 5.6v2.9M7 10.1v.4" />
      </>
    ),
  },
  off_track: {
    name: "Off track",
    shape: (
      <>
        <path d="M4.3 1h5.4L13 4.3v5.4L9.7 13H4.3L1 9.7V4.3z" fill="currentColor" stroke="none" />
        <path d="M4.8 4.8l4.4 4.4M9.2 4.8 4.8 9.2" stroke="var(--raised)" />
      </>
    ),
  },
};
export const healthName = (health: Health) => HEALTH[health].name;

/** How a project is doing: circle, triangle or octagon, always with its words. */
export function HealthMark({ health }: { health: Health }) {
  return (
    <span className="status" data-health={health}>
      <svg
        width="14"
        height="14"
        viewBox="0 0 14 14"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        aria-hidden="true"
      >
        {HEALTH[health].shape}
      </svg>
      {HEALTH[health].name}
    </span>
  );
}

export function Revision({ by }: { by: string }) {
  return (
    <span className="revision">
      <svg width="10" height="9" viewBox="0 0 10 9" fill="currentColor" aria-hidden="true">
        <path d="M5 0l5 9H0z" />
      </svg>
      {by}
    </span>
  );
}

interface NoticeProps {
  tone?: "plain" | "problem";
  children: ReactNode;
}

export function Notice({ tone = "plain", children }: NoticeProps) {
  return (
    <div className="notice" data-tone={tone} role={tone === "problem" ? "alert" : "status"}>
      {children}
    </div>
  );
}
