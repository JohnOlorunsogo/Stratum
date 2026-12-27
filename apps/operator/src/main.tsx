import "@stratum/ui/styles.css";
import "./app.css";
import { Button } from "@stratum/ui";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import {
  createHashHistory,
  createRootRoute,
  createRoute,
  createRouter,
  Link,
  Outlet,
  RouterProvider,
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
  if (me === undefined) return <p role="status">Loading</p>;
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
  return (
    <header className="head">
      <p className="mark">Stratum operators</p>
      <nav aria-label="Console">
        <Link to="/">Organizations</Link>
        <Link to="/system">System</Link>
        <Link to="/log">Log</Link>
      </nav>
      <p className="who">
        {name} <Left until={until} />
      </p>
      <Button
        kind="quiet"
        onPress={() => void run(() => api.POST("/api/sign-out")).then((ok) => ok && leave())}
      >
        Sign out
      </Button>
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
  return <span className="quiet">{minutes} min left</span>;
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
