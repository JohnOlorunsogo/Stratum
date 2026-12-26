import { Button, Pick } from "@stratum/ui";
import { useSuspenseQuery } from "@tanstack/react-query";
import { Link, Outlet, useNavigate, useParams } from "@tanstack/react-router";
import { type ReactNode, useState } from "react";
import { meQuery, projectsQuery } from "./data.ts";
import { Needs, useSignOut } from "./organizations.tsx";
import { ConfirmDialog } from "./prove.tsx";

const THEMES = { system: "System theme", light: "Light theme", dark: "Dark theme" } as const;
type Theme = keyof typeof THEMES;

function ThemeButton() {
  const [theme, setTheme] = useState<Theme>(
    () => (document.documentElement.dataset.theme as Theme | undefined) ?? "system",
  );
  function next() {
    const all = Object.keys(THEMES) as Theme[];
    const to = all[(all.indexOf(theme) + 1) % all.length] as Theme;
    if (to === "system") {
      delete document.documentElement.dataset.theme;
      localStorage.removeItem("theme");
    } else {
      document.documentElement.dataset.theme = to;
      localStorage.setItem("theme", to);
    }
    setTheme(to);
  }
  return (
    <Button kind="quiet" onPress={next}>
      {THEMES[theme]}
    </Button>
  );
}

function Frame({ top, nav }: { top: ReactNode; nav: ReactNode }) {
  const { data: me } = useSuspenseQuery(meQuery);
  const signOut = useSignOut();
  return (
    <div className="shell">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <header className="rail">
        {top}
        <div className="rail-main">{nav}</div>
        <div className="rail-foot">
          <Link to="/account" className="rail-me">
            {me.user.name}
          </Link>
          <div className="rail-actions">
            <ThemeButton />
            <Button kind="quiet" onPress={() => void signOut()}>
              Sign out
            </Button>
          </div>
        </div>
      </header>
      <main id="content" tabIndex={-1}>
        <Outlet />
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
      top={<p className="org-name">Stratum</p>}
      nav={
        <>
          <nav aria-label="You">
            <ul>
              <li>
                <Link to="/organizations" className="rail-link rail-plain">
                  Your organizations
                </Link>
              </li>
              <li>
                <Link to="/account" className="rail-link rail-plain">
                  Your account
                </Link>
              </li>
            </ul>
          </nav>
          {me.organizations.length > 0 && (
            <nav aria-label="Organizations">
              <h2 className="rail-title">Open</h2>
              <ul>
                {me.organizations.map((o) => (
                  <li key={o.id}>
                    <Link to="/o/$org" params={{ org: o.id }} className="rail-link rail-plain">
                      <span className="rail-name">{o.name}</span>
                    </Link>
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
  return <Shell org={org} />;
}

function Shell({ org }: { org: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  const { data: projects } = useSuspenseQuery(projectsQuery(org));
  const navigate = useNavigate();
  const here = me.organizations.find((o) => o.id === org);
  const administers = here?.role === "owner" || here?.role === "administrator";
  const creates = administers || (here?.role === "member" && here.members_create_projects);
  const audits = here?.extras.includes("auditor");

  return (
    <Frame
      top={
        me.organizations.length > 1 ? (
          <Pick
            label="Organization"
            value={org}
            choices={me.organizations.map((o) => ({ id: o.id, text: o.name }))}
            onChange={(id) => void navigate({ to: "/o/$org", params: { org: id } })}
          />
        ) : (
          <p className="org-name">{here?.name}</p>
        )
      }
      nav={
        <>
          <nav aria-label="Projects">
            <h2 className="rail-title">Projects</h2>
            <ul>
              {projects.map((p) => (
                <li key={p.id}>
                  <Link
                    to="/o/$org/p/$project"
                    params={{ org, project: p.id }}
                    className="rail-link"
                  >
                    <span className="code">{p.code}</span>
                    <span className="rail-name">{p.name}</span>
                  </Link>
                </li>
              ))}
              <li>
                <Link to="/o/$org/projects" params={{ org }} className="rail-link rail-plain">
                  All projects
                </Link>
              </li>
              {creates && (
                <li>
                  <Link to="/o/$org/new-project" params={{ org }} className="rail-link rail-plain">
                    New project
                  </Link>
                </li>
              )}
            </ul>
          </nav>
          <nav aria-label="Organization">
            <h2 className="rail-title">Organization</h2>
            <ul>
              {here?.role !== "guest" && (
                <li>
                  <Link to="/o/$org/teams" params={{ org }} className="rail-link rail-plain">
                    Teams
                  </Link>
                </li>
              )}
              {administers && (
                <>
                  <li>
                    <Link to="/o/$org/people" params={{ org }} className="rail-link rail-plain">
                      People
                    </Link>
                  </li>
                  <li>
                    <Link to="/o/$org/settings" params={{ org }} className="rail-link rail-plain">
                      Settings
                    </Link>
                  </li>
                </>
              )}
              {audits && (
                <li>
                  <Link to="/o/$org/audit" params={{ org }} className="rail-link rail-plain">
                    Audit log
                  </Link>
                </li>
              )}
              <li>
                <Link to="/organizations" className="rail-link rail-plain">
                  Your organizations
                  {me.offers.length > 0 && ` (${me.offers.length} waiting)`}
                </Link>
              </li>
            </ul>
          </nav>
        </>
      }
    />
  );
}
