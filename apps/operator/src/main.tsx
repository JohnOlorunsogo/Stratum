import "@stratum/ui/styles.css";
import "./app.css";
import { Button, Face, Tip } from "@stratum/ui";
import { Glyph, Mark } from "@stratum/ui/art";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import {
  createHashHistory,
  createRootRoute,
  createRoute,
  createRouter,
  Link,
  Outlet,
  RouterProvider,
  useRouterState,
} from "@tanstack/react-router";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, leave, meQuery, queries } from "./data.ts";
import { Enrol, SignIn } from "./door.tsx";
import { Health } from "./health.tsx";
import { Log } from "./log.tsx";
import { Organization } from "./organization.tsx";
import { Organizations } from "./organizations.tsx";
import { Plate, useAction } from "./parts.tsx";

function Inside() {
  const { data: me, error } = useQuery(meQuery);
  if (error) {
    return (
      <Plate title="The console does not answer">
        <p>Try again in a moment.</p>
        <Button onPress={() => void queries.invalidateQueries({ queryKey: ["me"] })}>
          Try again
        </Button>
      </Plate>
    );
  }
  if (me === undefined) {
    return (
      <main className="alone">
        <div className="pane">
          <p role="status">Loading</p>
        </div>
      </main>
    );
  }
  if (me === null) return <SignIn />;
  return (
    <>
      <Head name={me.name} until={me.until} />
      <main>
        <Outlet />
      </main>
    </>
  );
}

function Head({ name, until }: { name: string; until: string }) {
  const { run } = useAction();
  const onOrg = useRouterState({
    select: (s) => s.location.pathname.startsWith("/organizations/"),
  });
  return (
    <header className="head">
      <p className="mark">
        <Mark size={24} />
        <span>Stratum operators</span>
      </p>
      <nav aria-label="Console">
        <Tip text="Who uses Stratum: find one, let it in, or set its limits" side="bottom">
          <Link to="/" activeOptions={{ exact: true }} data-active={onOrg ? "" : undefined}>
            <Glyph name="organizations" size={16} />
            <span>Organizations</span>
          </Link>
        </Tip>
        <Tip text="Whether the background work and the audit logs are in order" side="bottom">
          <Link to="/system">
            <Glyph name="activity" size={16} />
            <span>System</span>
          </Link>
        </Tip>
        <Tip text="What each of us did in here, and why" side="bottom">
          <Link to="/log">
            <Glyph name="audit" size={16} />
            <span>Log</span>
          </Link>
        </Tip>
      </nav>
      <div className="who">
        <span className="who-person">
          <Face name={name} size={24} />
          <span>{name}</span>
        </span>
        <Left until={until} />
        <Button
          kind="quiet"
          tip="Coming back needs your key and a reason again"
          onPress={() => void run(() => api.POST("/api/sign-out")).then((ok) => ok && leave())}
        >
          <Glyph name="sign-out" size={16} />
          <span>Sign out</span>
        </Button>
      </div>
    </header>
  );
}

/** How much of the hour is left. At its end, everything goes from the screen. */
function Left({ until }: { until: string }) {
  const left = () => Math.ceil((Date.parse(until) - Date.now()) / 60_000);
  const [minutes, setMinutes] = useState(left);
  useEffect(() => {
    const timer = setInterval(() => {
      if (Date.parse(until) <= Date.now()) leave();
      setMinutes(Math.ceil((Date.parse(until) - Date.now()) / 60_000));
    }, 1_000);
    return () => clearInterval(timer);
  }, [until]);
  const low = minutes <= 5;
  return (
    <span className={low ? "left left-low" : "left quiet"}>
      {low && <Glyph name="warning" size={14} />}
      <span>{minutes} min left</span>
    </span>
  );
}

const root = createRootRoute({ component: Outlet });
const inside = createRoute({ getParentRoute: () => root, id: "inside", component: Inside });
const at = <P extends string>(path: P, component: () => React.ReactNode) =>
  createRoute({ getParentRoute: () => inside, path, component });
const organization = createRoute({
  getParentRoute: () => inside,
  path: "/organizations/$org",
  component: function One() {
    const { org } = organization.useParams();
    return <Organization key={org} id={org} />;
  },
});
const enrol = createRoute({
  getParentRoute: () => root,
  path: "/enrol/$token",
  component: function Page() {
    return <Enrol token={enrol.useParams().token} />;
  },
});
const router = createRouter({
  routeTree: root.addChildren([
    inside.addChildren([
      at("/", Organizations),
      organization,
      at("/system", Health),
      at("/log", Log),
    ]),
    enrol,
  ]),
  history: createHashHistory(),
  defaultNotFoundComponent: () => (
    <Plate title="There is nothing here">
      <Link to="/">Organizations</Link>
    </Plate>
  ),
});
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

createRoot(document.getElementById("root") as HTMLElement).render(
  <StrictMode>
    <QueryClientProvider client={queries}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
