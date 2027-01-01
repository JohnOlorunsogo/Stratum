import type { Me } from "@stratum/api-client";
import { Button, Face, Pick, Tip } from "@stratum/ui";
import { Glyph, type GlyphName, Mark } from "@stratum/ui/art";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import {
  createLink,
  Link,
  Outlet,
  useLocation,
  useNavigate,
  useParams,
} from "@tanstack/react-router";
import {
  type AnchorHTMLAttributes,
  forwardRef,
  type ReactNode,
  Suspense,
  useEffect,
  useRef,
} from "react";
import { portalsQuery, useLivePortal } from "./client-data.ts";
import { meQuery, projectQuery, projectsQuery } from "./data.ts";
import { guideFor } from "./docs/where.ts";
import { useOpenInSight } from "./in-sight.ts";
import { unreadQuery, useLiveNotices, useZone } from "./notices.ts";
import { Needs, useSignOut } from "./organizations.tsx";
import { InMain } from "./parts.tsx";
import { PeopleOf } from "./person-face.tsx";
import { sayDay } from "./plan-words.ts";
import { Loading } from "./project.tsx";
import { ConfirmDialog } from "./prove.tsx";
import { chooseTheme, useTheme } from "./theme.ts";
import { waitingSheetsQuery } from "./time.ts";
import { RailTimer } from "./timer.tsx";
import { Uploads } from "./upload-tray.tsx";

/** Always goes to the other look, so every press changes what is seen. */
function ThemeButton() {
  const { dark } = useTheme();
  return (
    <Button
      kind="quiet"
      tip="Changes the colors in this browser. Your account page can follow the device instead"
      onPress={() => chooseTheme(dark ? "light" : "dark")}
    >
      <Glyph name={dark ? "theme-light" : "theme-dark"} size={18} />
      <span className="rail-action-label">{dark ? "Use light theme" : "Use dark theme"}</span>
    </Button>
  );
}

interface BaseRailLinkProps extends Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "className"> {
  glyph?: GlyphName;
  code?: string;
  after?: ReactNode;
  /** What is found there. */
  tip?: string;
  children?: ReactNode;
}

const BaseRailLink = forwardRef<HTMLAnchorElement, BaseRailLinkProps>(function BaseRailLink(
  { glyph, code, after, tip, children, ...props },
  ref,
) {
  const link = (
    <a ref={ref} {...props} className="rail-link">
      {glyph && <Glyph name={glyph} size={22} />}
      {code && <span className="code rail-code">{code}</span>}
      <span className="rail-name">{children}</span>
      {after}
    </a>
  );
  return tip ? (
    <Tip text={tip} side="right">
      {link}
    </Tip>
  ) : (
    link
  );
});

const RailLink = createLink(BaseRailLink);

function RailPill({ count, words }: { count: string | number; words: string }) {
  return (
    <>
      <span className="visually-hidden">{words}</span>
      <span className="rail-pill" aria-hidden="true">
        {count}
      </span>
    </>
  );
}

/** To the page that explains this screen. In a tab of its own, so nothing half typed is lost. */
function GuideLink() {
  const page = useLocation({
    select: (l) => guideFor(l.pathname, (l.search as { show?: string }).show),
  });
  return (
    <Tip text="Explains the screen you are on, in a new tab" side="right">
      <Link to="/docs/$page" params={{ page }} target="_blank" className="rail-link">
        <Glyph name="external" size={18} />
        <span className="rail-name">Documentation</span>
      </Link>
    </Tip>
  );
}

interface FrameProps {
  top: ReactNode;
  nav: ReactNode;
  /** What stays in sight however far the rest scrolls. */
  foot?: ReactNode;
  /** What everyone here has to know, above every page. */
  say?: ReactNode;
}

function Frame({ top, nav, foot, say }: FrameProps) {
  const { data: me } = useSuspenseQuery(meQuery);
  const signOut = useSignOut();
  const navRef = useRef<HTMLDivElement>(null);
  useOpenInSight(navRef);

  return (
    <div className="shell">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <header className="rail">
        <div className="rail-top">{top}</div>
        <div className="rail-main" ref={navRef}>
          {nav}
        </div>
        {foot && <div className="rail-extra">{foot}</div>}
        <div className="rail-foot">
          <Tip text="Your account: name, picture, sign-in and devices" side="right">
            <Link to="/account" className="rail-me">
              <Face name={me.user.name} size={30} picture={me.picture} />
              <span className="rail-name">{me.user.name}</span>
            </Link>
          </Tip>
          <div className="rail-actions">
            <GuideLink />
            <ThemeButton />
            <Button
              kind="quiet"
              tip="Ends your session in this browser. Other devices stay signed in"
              onPress={() => void signOut()}
            >
              <Glyph name="sign-out" size={18} />
              <span className="rail-action-label">Sign out</span>
            </Button>
          </div>
        </div>
      </header>
      <main id="content" tabIndex={-1}>
        {say}
        <InMain value>
          <Suspense fallback={<Loading what="the page" />}>
            <Outlet />
          </Suspense>
        </InMain>
      </main>
      <ConfirmDialog />
    </div>
  );
}

/** Pages about the person, outside any one organization. */
export function Inside() {
  const { data: me } = useSuspenseQuery(meQuery);
  return (
    <Frame
      top={
        <p className="org-name">
          <Mark size={26} />
          <span>Stratum</span>
        </p>
      }
      nav={
        <>
          <nav aria-label="You">
            <ul>
              <li>
                <RailLink
                  to="/organizations"
                  tip="Switch, join or create an organization"
                  glyph="organizations"
                >
                  Your organizations
                </RailLink>
              </li>
              <li>
                <RailLink to="/account" tip="Name, picture, sign-in and devices" glyph="account">
                  Your account
                </RailLink>
              </li>
            </ul>
          </nav>
          {me.organizations.length > 0 && (
            <nav aria-label="Organizations">
              <h2 className="rail-title">Open</h2>
              <ul>
                {me.organizations.map((o) => (
                  <li key={o.id}>
                    <RailLink to="/o/$org" params={{ org: o.id }} glyph="organizations">
                      {o.name}
                    </RailLink>
                  </li>
                ))}
              </ul>
            </nav>
          )}
        </>
      }
    />
  );
}

/** An organization, once it has everything it asks for. */
export function Gate() {
  const { org } = useParams({ from: "/o/$org" });
  const { data: me } = useSuspenseQuery(meQuery);
  const here = me.organizations.find((o) => o.id === org);
  if (here?.need) {
    return (
      <>
        <Needs org={here} />
        <ConfirmDialog />
      </>
    );
  }
  return here?.role === "guest" ? (
    <ClientShell org={org} name={here.name} />
  ) : (
    <PeopleOf value={org}>
      <Shell org={org} />
    </PeopleOf>
  );
}

/** For clients: their projects, and what is new. Nothing of how the firm works. */
function ClientShell({ org, name }: { org: string; name: string }) {
  useLiveNotices(org);
  useLivePortal(org);
  useZone(org);
  const { data: me } = useSuspenseQuery(meQuery);
  const { data: projects } = useQuery(portalsQuery(org));
  const closed = me.organizations.find((o) => o.id === org)?.read_only;
  return (
    <Frame
      say={
        closed && (
          <div className="ending" role="status">
            <Glyph name="warning" size={20} />
            <p>Nothing can be changed here for now. You can still read everything.</p>
          </div>
        )
      }
      top={
        <p className="org-name">
          <Mark size={26} />
          <span>{name}</span>
        </p>
      }
      nav={
        <>
          <nav aria-label="Your projects" className="client-rail">
            <h2 className="rail-title">Your projects</h2>
            <ul>
              {projects?.map((p) => (
                <li key={p.id}>
                  <RailLink
                    to="/o/$org/portal/$project"
                    params={{ org, project: p.id }}
                    glyph="projects"
                    after={
                      p.waiting > 0 && (
                        <RailPill count={p.waiting} words={` ${p.waiting} waiting for you`} />
                      )
                    }
                  >
                    {p.name}
                  </RailLink>
                </li>
              ))}
            </ul>
          </nav>
          <nav aria-label="Organization">
            <h2 className="rail-title">You</h2>
            <ul>
              <li>
                <RailLink
                  to="/o/$org/notifications"
                  tip="What others did that concerns you"
                  params={{ org }}
                  glyph="notifications"
                  after={<Unread org={org} />}
                >
                  Notifications
                </RailLink>
              </li>
              <li>
                <RailLink
                  to="/organizations"
                  tip="Switch, join or create an organization"
                  glyph="organizations"
                  after={
                    me.offers.length > 0 && (
                      <RailPill count={me.offers.length} words={` (${me.offers.length} waiting)`} />
                    )
                  }
                >
                  Your organizations
                </RailLink>
              </li>
            </ul>
          </nav>
        </>
      }
    />
  );
}

type Here = Me["organizations"][number];

/** The plan is over, or will be within days. */
function Ending({ here, pays }: { here: Here; pays: boolean }) {
  if (!here.read_only && !here.ends_at) return null;
  return (
    <div className="ending" role="status">
      <Glyph name="warning" size={20} />
      <p>
        {here.read_only
          ? "The plan has ended. Everything can be read and exported, but nothing can be changed. "
          : `The plan ends on ${sayDay(here.ends_at as string)}. After that nothing can be changed. `}
        {pays ? (
          <Link to="/o/$org/plan" params={{ org: here.id }}>
            Choose a plan
          </Link>
        ) : (
          "An owner can choose a plan."
        )}
      </p>
    </div>
  );
}

/** Without the word "waiting", " (3)" would say nothing to someone who only hears it. */
function Waiting({ org }: { org: string }) {
  const { data: sheets } = useQuery(waitingSheetsQuery(org));
  const mine = sheets?.filter((s) => s.may_decide).length;
  return mine ? <RailPill count={mine} words={` (${mine} waiting)`} /> : null;
}

const MAC = /Mac|iP(hone|ad)/.test(navigator.platform);
const KEY = MAC ? "Meta" : "Control";

/** Cmd or Ctrl with K opens the search, or goes back to its box. */
function useSearchKey(org: string): void {
  const navigate = useNavigate();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const only = MAC ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey;
      // In a text, someone may mean to make a link with it
      const writing = e.target instanceof HTMLElement && e.target.isContentEditable;
      if (e.key.toLowerCase() !== "k" || !only || e.shiftKey || e.altKey || writing) return;
      e.preventDefault();
      const box = document.querySelector<HTMLInputElement>(".find-box input");
      if (box) box.select();
      else void navigate({ to: "/o/$org/search", params: { org } });
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [org, navigate]);
}

function Unread({ org }: { org: string }) {
  const { data: unread } = useQuery(unreadQuery(org));
  if (!unread) return null;
  const shown = unread >= 100 ? "99+" : unread;
  return <RailPill count={shown} words={` (${shown} new)`} />;
}

function Shell({ org }: { org: string }) {
  useLiveNotices(org);
  useZone(org);
  useSearchKey(org);
  const { data: me } = useSuspenseQuery(meQuery);
  const { data: projects } = useSuspenseQuery(projectsQuery(org));
  const navigate = useNavigate();
  // The open project is always in the rail, even when it is not among the first few
  const { project: openId } = useParams({ strict: false });
  const { data: open } = useQuery({ ...projectQuery(org, openId ?? ""), enabled: Boolean(openId) });
  const shown = openId && !projects.some((p) => p.id === openId) ? open : undefined;
  const here = me.organizations.find((o) => o.id === org);
  const administers = here?.role === "owner" || here?.role === "administrator";
  const creates = administers || (here?.role === "member" && here.members_create_projects);
  const audits = here?.extras.includes("auditor");
  const pays = here?.role === "owner" || here?.extras.includes("billing");

  return (
    <Frame
      say={here && <Ending here={here} pays={Boolean(pays)} />}
      foot={
        <>
          <RailTimer key={org} org={org} />
          <Uploads key={`up ${org}`} org={org} />
        </>
      }
      top={
        me.organizations.length > 1 ? (
          <div className="org-pick">
            <Mark size={26} />
            <Pick
              label="Organization"
              value={org}
              choices={me.organizations.map((o) => ({ id: o.id, text: o.name }))}
              onChange={(id) => void navigate({ to: "/o/$org", params: { org: id } })}
            />
          </div>
        ) : (
          <p className="org-name">
            <Mark size={26} />
            <span>{here?.name}</span>
          </p>
        )
      }
      nav={
        <>
          <nav aria-label="Work">
            <ul>
              {administers && (
                <li>
                  <RailLink
                    to="/o/$org/dashboard"
                    tip="How the projects, the team and the clients stand, all at once"
                    params={{ org }}
                    glyph="overview"
                  >
                    Dashboard
                  </RailLink>
                </li>
              )}
              <li>
                <RailLink
                  to="/o/$org"
                  params={{ org }}
                  activeOptions={{ exact: true }}
                  tip="Your tasks from every project, the next ones first"
                  glyph="my-work"
                >
                  My Work
                </RailLink>
              </li>
              <li>
                <RailLink
                  to="/o/$org/search"
                  tip="Finds projects, tasks and comments you may open"
                  params={{ org }}
                  glyph="search"
                  aria-keyshortcuts={`${KEY}+K`}
                  after={
                    <span className="rail-shortcut" aria-hidden="true">
                      {MAC ? "⌘K" : "Ctrl K"}
                    </span>
                  }
                >
                  Search
                </RailLink>
              </li>
              <li>
                <RailLink
                  to="/o/$org/notifications"
                  tip="What others did that concerns you"
                  params={{ org }}
                  glyph="notifications"
                  after={<Unread org={org} />}
                >
                  Notifications
                </RailLink>
              </li>
              <li>
                <RailLink
                  to="/o/$org/projects"
                  tip="Every project you may open, and those that are archived"
                  params={{ org }}
                  glyph="projects"
                >
                  All projects
                </RailLink>
              </li>
              {here?.role !== "guest" && (
                <>
                  <li>
                    <RailLink
                      to="/o/$org/clients"
                      tip="The firms you work for, their projects and their people"
                      params={{ org }}
                      glyph="clients"
                    >
                      Clients
                    </RailLink>
                  </li>
                  <li>
                    <RailLink
                      to="/o/$org/teams"
                      tip="Groups of people you can add to a project at once"
                      params={{ org }}
                      glyph="teams"
                    >
                      Teams
                    </RailLink>
                  </li>
                  <li>
                    <RailLink
                      to="/o/$org/templates"
                      tip="Plans to start a project from, ours and your own"
                      params={{ org }}
                      glyph="templates"
                    >
                      Templates
                    </RailLink>
                  </li>
                </>
              )}
            </ul>
          </nav>
          <nav aria-label="Time">
            <h2 className="rail-title">Time</h2>
            <ul>
              <li>
                <RailLink
                  to="/o/$org/time"
                  tip="Your week: write down hours and submit them"
                  params={{ org }}
                  glyph="my-time"
                >
                  My time
                </RailLink>
              </li>
              {here?.role !== "guest" && (
                <>
                  <li>
                    <RailLink
                      to="/o/$org/approvals"
                      tip="Weeks of others that wait for your decision"
                      params={{ org }}
                      glyph="approvals"
                      after={<Waiting org={org} />}
                    >
                      Approvals
                    </RailLink>
                  </li>
                  <li>
                    <RailLink
                      to="/o/$org/billing"
                      tip="Approved time and expenses, ready to be invoiced"
                      params={{ org }}
                      glyph="billing"
                    >
                      Billing
                    </RailLink>
                  </li>
                </>
              )}
              {administers && (
                <li>
                  <RailLink
                    to="/o/$org/rates"
                    tip="What an hour costs the client, by person or job role"
                    params={{ org }}
                    glyph="rates"
                  >
                    Rates
                  </RailLink>
                </li>
              )}
            </ul>
          </nav>
          <nav aria-label="Your projects" className="rail-projects">
            <h2 className="rail-title">Your projects</h2>
            <ul>
              {(shown ? [...projects, shown] : projects).map((p) => (
                <li key={p.id}>
                  <RailLink
                    to="/o/$org/p/$project"
                    params={{ org, project: p.id }}
                    code={p.code}
                    tip={p.name}
                  >
                    {p.name}
                  </RailLink>
                </li>
              ))}
              {creates && (
                <li>
                  <RailLink
                    to="/o/$org/new-project"
                    tip="Start empty, from a template or from another project"
                    params={{ org }}
                    glyph="add"
                  >
                    New project
                  </RailLink>
                </li>
              )}
            </ul>
          </nav>
          <nav aria-label="Organization">
            <h2 className="rail-title">Organization</h2>
            <ul>
              {administers && (
                <>
                  <li>
                    <RailLink
                      to="/o/$org/people"
                      tip="Invite people, and choose what each may do"
                      params={{ org }}
                      glyph="people"
                    >
                      People
                    </RailLink>
                  </li>
                  <li>
                    <RailLink
                      to="/o/$org/settings"
                      tip="Name, security rules, email domains, single sign-on and export"
                      params={{ org }}
                      glyph="settings"
                    >
                      Settings
                    </RailLink>
                  </li>
                </>
              )}
              {(administers || pays) && (
                <li>
                  <RailLink
                    to="/o/$org/plan"
                    tip="What you pay for, seats and invoices"
                    params={{ org }}
                    glyph="plan"
                  >
                    Plan
                  </RailLink>
                </li>
              )}
              <li>
                <RailLink
                  to="/o/$org/api-keys"
                  tip="Let a program work in Stratum as you"
                  params={{ org }}
                  glyph="api-keys"
                >
                  API keys
                </RailLink>
              </li>
              {audits && (
                <li>
                  <RailLink
                    to="/o/$org/audit"
                    tip="Who changed what, and when"
                    params={{ org }}
                    glyph="audit"
                  >
                    Audit log
                  </RailLink>
                </li>
              )}
              <li>
                <RailLink
                  to="/organizations"
                  tip="Switch, join or create an organization"
                  glyph="organizations"
                  after={
                    me.offers.length > 0 && (
                      <RailPill count={me.offers.length} words={` (${me.offers.length} waiting)`} />
                    )
                  }
                >
                  Your organizations
                </RailLink>
              </li>
            </ul>
          </nav>
        </>
      }
    />
  );
}
