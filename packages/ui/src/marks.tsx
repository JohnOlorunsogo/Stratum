import type { ReactNode } from "react";

export type Category = "backlog" | "ready" | "active" | "done" | "cancelled";

const SHAPES: Record<Category, ReactNode> = {
  backlog: <circle cx="7" cy="7" r="5.25" strokeDasharray="2 2.1" />,
  ready: <circle cx="7" cy="7" r="5.25" />,
  active: (
    <>
      <circle cx="7" cy="7" r="5.25" />
      <path d="M7 3.5a3.5 3.5 0 0 1 0 7z" fill="currentColor" stroke="none" />
    </>
  ),
  done: (
    <>
      <circle cx="7" cy="7" r="6" fill="currentColor" stroke="none" />
      <path d="M4.3 7.2 6.2 9l3.5-3.8" stroke="var(--sheet)" />
    </>
  ),
  cancelled: (
    <>
      <circle cx="7" cy="7" r="5.25" />
      <path d="M4.5 9.5l5-5" />
    </>
  ),
};

export function StatusMark({ category, name }: { category: Category; name: string }) {
  return (
    <span className="status" data-category={category}>
      <svg
        width="14"
        height="14"
        viewBox="0 0 14 14"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        aria-hidden="true"
      >
        {SHAPES[category]}
      </svg>
      {name}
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
