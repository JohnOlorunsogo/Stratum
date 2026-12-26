import { Button, Pick } from "@stratum/ui";
import { useSuspenseQuery } from "@tanstack/react-query";
import { Link, Outlet, useNavigate, useParams } from "@tanstack/react-router";
import { useState } from "react";
import { api, meQuery, projectsQuery, queries } from "./data.ts";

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

export function Shell() {
  const { org } = useParams({ from: "/o/$org" });
  const { data: me } = useSuspenseQuery(meQuery);
  const { data: projects } = useSuspenseQuery(projectsQuery(org));
  const navigate = useNavigate();

  async function signOut() {
    await api.POST("/v1/auth/sign-out");
    queries.clear();
    await navigate({ to: "/sign-in" });
  }

  return (
    <div className="shell">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <header className="rail">
        {me.organizations.length > 1 ? (
          <Pick
            label="Organization"
            value={org}
            choices={me.organizations.map((o) => ({ id: o.id, text: o.name }))}
            onChange={(id) => void navigate({ to: "/o/$org", params: { org: id } })}
          />
        ) : (
          <p className="org-name">{me.organizations[0]?.name}</p>
        )}
        <nav aria-label="Projects">
          <h2 className="rail-title">Projects</h2>
          <ul>
            {projects.map((p) => (
              <li key={p.id}>
                <Link to="/o/$org/p/$project" params={{ org, project: p.id }} className="rail-link">
                  <span className="code">{p.code}</span>
                  <span className="rail-name">{p.name}</span>
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <div className="rail-foot">
          <p>{me.user.name}</p>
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
    </div>
  );
}
