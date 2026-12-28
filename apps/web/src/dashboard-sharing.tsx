/** An owner chooses what administrators see on their dashboard. Each change takes hold at once. */
import { ApiError, type SharingChange, type SharingView } from "@stratum/api-client";
import { Button, Drawer, Segments, Switch } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useRef, useState } from "react";
import { words } from "./action.ts";
import { changeSharing, sharingQuery } from "./dashboard-data.ts";
import { Problem } from "./parts.tsx";

const Mini = ({ children }: { children: ReactNode }) => (
  <svg className="dash-mini" viewBox="0 0 34 22" fill="none" aria-hidden="true">
    {children}
  </svg>
);
const bars = (color: string) => (
  <Mini>
    <path d="M0 4h28M0 11h19M0 18h11" stroke={`var(--chart-${color})`} strokeWidth="4" />
  </Mini>
);
const ART = {
  presence: (
    <Mini>
      <path
        d="M0 5h34M0 17h34"
        stroke="var(--chart-time-rest)"
        strokeWidth="8"
        strokeDasharray="7 2"
      />
    </Mini>
  ),
  sign_in: (
    <Mini>
      <path d="M0 11h20" stroke="var(--done)" strokeWidth="9" />
      <path d="M22 11h7" stroke="var(--chart-time)" strokeWidth="9" />
      <path d="M31 11h3" stroke="var(--danger)" strokeWidth="9" />
    </Mini>
  ),
  timesheets: bars("time"),
  hours: bars("time"),
  projects: bars("plan"),
  weeks: (
    <Mini>
      <path d="M4 22V9M12 22V5M20 22V12M28 22V2" stroke="var(--chart-plan)" strokeWidth="5" />
    </Mini>
  ),
  milestones: (
    <Mini>
      <path d="M0 11h34" stroke="var(--line-control)" />
      <path d="M7 6l5 5-5 5-5-5zM24 6l5 5-5 5-5-5z" fill="var(--chart-plan)" />
    </Mini>
  ),
  waiting: bars("client"),
  budgets: bars("money"),
  to_bill: bars("money"),
};

type Part = Exclude<keyof typeof ART, "budgets">;
type Shared = Required<SharingChange>;
const TEAM: [Part, string, string][] = [
  ["presence", "Who is here this week", "By team, from time off and holidays"],
  ["sign_in", "How people sign in", "How many still need a second step"],
  ["timesheets", "Timesheets of last week", "Approved, waiting and not sent, by team"],
  ["hours", "Hours by team", "Billable share of the hours available"],
];
const WORK: [Part, string, string][] = [
  ["projects", "Projects", "Health, progress and what is late"],
  ["weeks", "Tasks finished and added", "Week by week"],
  ["milestones", "Milestones ahead", "The next five weeks"],
  ["waiting", "Waiting for clients", "How long questions have waited"],
];

interface Props {
  org: string;
  isOpen: boolean;
  onClose: () => void;
  onLook: () => void;
}

export function SharingDrawer({ org, isOpen, onClose, onLook }: Props) {
  const { data: now, error } = useQuery({ ...sharingQuery(org), enabled: isOpen });
  return (
    <Drawer
      title="What administrators see"
      isOpen={isOpen}
      onClose={onClose}
      foot={
        <>
          <Button onPress={onLook}>See their dashboard</Button>
          <Button kind="primary" onPress={onClose}>
            Done
          </Button>
        </>
      }
    >
      {now ? (
        <Choices org={org} now={now} />
      ) : error ? (
        <Problem>{words(error)}</Problem>
      ) : (
        <p role="status">Loading what they see…</p>
      )}
    </Drawer>
  );
}

function Choices({ org, now }: { org: string; now: SharingView }) {
  const [shared, setShared] = useState<Shared>(now);
  const [problem, setProblem] = useState<string | null>(null);
  // One after the other, each on top of what the last one made
  const version = useRef(now.version);
  const last = useRef(Promise.resolve());

  function change(values: SharingChange) {
    setShared((s) => ({ ...s, ...values }));
    setProblem(null);
    last.current = last.current.then(async () => {
      try {
        version.current = (await changeSharing(org, version.current, values)).version;
      } catch (e) {
        if (e instanceof ApiError && e.status === 412 && e.current) {
          const theirs = e.current as SharingView;
          version.current = theirs.version;
          setShared(theirs);
          setProblem("Another owner changed this at the same moment. This is what is on now.");
          return;
        }
        // Back to how it was, or the switch would say something that is not so
        setShared((s) => ({
          ...s,
          ...Object.fromEntries(
            Object.entries(values).map(([k, v]) => [
              k,
              k === "budgets" ? now.budgets : typeof v === "boolean" ? !v : v,
            ]),
          ),
        }));
        setProblem(words(e));
      }
    });
  }

  const part = ([key, name, about]: [Part, string, string]) => (
    <Switch
      key={key}
      label={name}
      about={about}
      art={ART[key]}
      isSelected={shared[key]}
      onChange={(on) => change({ [key]: on })}
    />
  );
  const many = now.administrators;
  return (
    <div className="dash-sharing">
      <p>
        {many === 0
          ? "Nobody is an administrator yet. This is what they will see."
          : many === 1
            ? "For your administrator, and for any who come later."
            : `The same for all ${many} administrators.`}{" "}
        What is off is not sent to them at all.
      </p>
      <Problem>{problem}</Problem>
      <h3>The team</h3>
      {TEAM.map(part)}
      <h3>The work</h3>
      {WORK.map(part)}
      <h3>Money</h3>
      <div className="dash-budgets">
        {ART.budgets}
        <p className="switch-words">
          <span className="switch-name">Budgets</span>
          <span className="field-hint">
            {shared.projects
              ? "In the list of projects"
              : "Shown in the list of projects, which is off"}
          </span>
        </p>
        <Segments
          label="Budgets"
          value={shared.budgets}
          choices={[
            { id: "off", text: "Off" },
            { id: "percent", text: "Percent only" },
            { id: "amounts", text: "Amounts" },
          ]}
          onChange={(budgets) => change({ budgets })}
        />
      </div>
      {part(["to_bill", "Ready to bill", "Amounts by client"])}
      <p className="dash-note">
        “To see to” is always there, because it is their work. Your plan and payments are not on
        their dashboard. Each change is written to the audit log.
      </p>
    </div>
  );
}
