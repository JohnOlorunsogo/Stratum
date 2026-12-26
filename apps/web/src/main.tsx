import "@stratum/ui/styles.css";
import "./app.css";
import { ApiError } from "@stratum/api-client";
import { Button, Notice } from "@stratum/ui";
import { QueryClientProvider } from "@tanstack/react-query";
import {
  createRootRoute,
  createRoute,
  createRouter,
  type ErrorComponentProps,
  Outlet,
  RouterProvider,
  redirect,
} from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { meQuery, projectsQuery, queries } from "./data.ts";
import { ProjectPage } from "./project.tsx";
import { Shell } from "./shell.tsx";
import { SignIn } from "./sign-in.tsx";

const root = createRootRoute({ component: Outlet });

const signIn = createRoute({ getParentRoute: () => root, path: "/sign-in", component: SignIn });

const home = createRoute({
  getParentRoute: () => root,
  path: "/",
  beforeLoad: async () => {
    const me = await signedIn();
    const first = me.organizations[0];
    if (first) throw redirect({ to: "/o/$org", params: { org: first.id } });
  },
  component: () => (
    <main className="alone">
      <h1>No organization yet</h1>
      <p>You are signed in, but you do not belong to an organization. Ask for an invitation.</p>
    </main>
  ),
});

const org = createRoute({
  getParentRoute: () => root,
  path: "/o/$org",
  beforeLoad: async ({ params }) => {
    const me = await signedIn();
    if (!me.organizations.some((o) => o.id === params.org)) throw new ApiError(404, {});
  },
  loader: ({ params }) => queries.ensureQueryData(projectsQuery(params.org)),
  component: Shell,
});

const orgHome = createRoute({
  getParentRoute: () => org,
  path: "/",
  beforeLoad: async ({ params }) => {
    const [first] = await queries.ensureQueryData(projectsQuery(params.org));
    if (first) {
      throw redirect({ to: "/o/$org/p/$project", params: { org: params.org, project: first.id } });
    }
  },
  component: () => (
    <div className="empty">
      <h1>No projects yet</h1>
      <p>Projects you create or are added to appear here.</p>
    </div>
  ),
});

const projectRoute = createRoute({
  getParentRoute: () => org,
  path: "/p/$project",
  validateSearch: (s: Record<string, unknown>): { task?: string } =>
    typeof s.task === "string" ? { task: s.task } : {},
  component: function Route() {
    const { org, project } = projectRoute.useParams();
    // A new project is a new page: nothing half typed carries over
    return <ProjectPage key={project} org={org} project={project} />;
  },
});

async function signedIn() {
  try {
    return await queries.ensureQueryData(meQuery);
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) throw redirect({ to: "/sign-in" });
    throw e;
  }
}

function Failed({ error, reset }: ErrorComponentProps) {
  const missing = error instanceof ApiError && error.status === 404;
  return (
    <main className="alone">
      <h1>{missing ? "Nothing here" : "This page did not load"}</h1>
      {missing ? (
        <p>It may have been removed, or you may not have access to it.</p>
      ) : (
        <Notice tone="problem">
          <p>The server did not answer as expected. What you saved before is safe.</p>
        </Notice>
      )}
      <Button onPress={missing ? () => location.assign("/") : reset}>
        {missing ? "Go to your projects" : "Try again"}
      </Button>
    </main>
  );
}

const router = createRouter({
  routeTree: root.addChildren([signIn, home, org.addChildren([orgHome, projectRoute])]),
  defaultErrorComponent: Failed,
  defaultNotFoundComponent: () => <Failed error={new ApiError(404, {})} reset={() => {}} />,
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
