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
  Link,
  Outlet,
  RouterProvider,
  redirect,
} from "@tanstack/react-router";
import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { Account } from "./account.tsx";
import { AuditLog } from "./audit.tsx";
import { ClientPage, Clients } from "./clients.tsx";
import {
  firstProjectQuery,
  forget,
  meQuery,
  organizationQuery,
  projectsQuery,
  queries,
} from "./data.ts";
import { tokenFor } from "./emailed.ts";
import { Invitation, Recover, Start } from "./enrol.tsx";
import { NewProject, Organizations } from "./organizations.tsx";
import { Overview } from "./overview.tsx";
import { People } from "./people.tsx";
import { ProjectPage } from "./project.tsx";
import { ProjectMembers } from "./project-members.tsx";
import { ProjectSetup } from "./project-setup.tsx";
import { Projects } from "./projects.tsx";
import { whenSessionEnds } from "./session.ts";
import { Settings } from "./settings.tsx";
import { Gate, Inside } from "./shell.tsx";
import { AskRecovery, CheckEmail, SignIn, SignUp } from "./sign-in.tsx";
import { Teams } from "./teams.tsx";
import { Trash } from "./trash.tsx";

const root = createRootRoute({ component: Outlet });

const text = (s: Record<string, unknown>, name: string) =>
  typeof s[name] === "string" ? { [name]: s[name] as string } : {};

// --- pages anyone can open ----------------------------------------------------

const signIn = createRoute({
  getParentRoute: () => root,
  path: "/sign-in",
  validateSearch: (s: Record<string, unknown>): { back?: string; problem?: string } => ({
    ...text(s, "back"),
    ...text(s, "problem"),
  }),
  component: SignIn,
});
const signUp = createRoute({ getParentRoute: () => root, path: "/sign-up", component: SignUp });
const checkEmail = createRoute({
  getParentRoute: () => root,
  path: "/check-email",
  component: CheckEmail,
});
const recover = createRoute({
  getParentRoute: () => root,
  path: "/recover",
  component: function Route() {
    const [emailed] = useState(() => tokenFor("/recover") !== "");
    return emailed ? <Recover /> : <AskRecovery />;
  },
});
const start = createRoute({ getParentRoute: () => root, path: "/start", component: Start });
const invitation = createRoute({
  getParentRoute: () => root,
  path: "/invitation",
  component: Invitation,
});

// --- pages for someone who is signed in ---------------------------------------

const home = createRoute({
  getParentRoute: () => root,
  path: "/",
  beforeLoad: async ({ location }) => {
    const me = await signedIn(location.href);
    const first = me.organizations.find((o) => !o.need) ?? me.organizations[0];
    if (first && me.offers.length === 0) {
      throw redirect({ to: "/o/$org", params: { org: first.id } });
    }
    throw redirect({ to: "/organizations" });
  },
});

const inside = createRoute({
  getParentRoute: () => root,
  id: "/inside",
  beforeLoad: ({ location }) => signedIn(location.href),
  component: Inside,
});
const organizations = createRoute({
  getParentRoute: () => inside,
  path: "/organizations",
  component: Organizations,
});
const account = createRoute({
  getParentRoute: () => inside,
  path: "/account",
  validateSearch: (s: Record<string, unknown>): { problem?: string } => text(s, "problem"),
  component: Account,
});

const org = createRoute({
  getParentRoute: () => root,
  path: "/o/$org",
  beforeLoad: async ({ params, location }) => {
    const me = await signedIn(location.href);
    const here = me.organizations.find((o) => o.id === params.org);
    if (!here) throw new ApiError(404, {});
    return { here };
  },
  loader: async ({ params, context }) => {
    if (!context.here.need) await queries.ensureQueryData(projectsQuery(params.org));
  },
  component: Gate,
});

const orgHome = createRoute({
  getParentRoute: () => org,
  path: "/",
  beforeLoad: async ({ params, context }) => {
    if (context.here.need) return;
    const [mine] = await queries.ensureQueryData(projectsQuery(params.org));
    const first = mine ?? (await queries.ensureQueryData(firstProjectQuery(params.org)));
    if (first) {
      throw redirect({ to: "/o/$org/p/$project", params: { org: params.org, project: first.id } });
    }
  },
  component: function Route() {
    const params = org.useParams();
    return (
      <div className="empty">
        <h1>No projects yet</h1>
        <p>Projects you create or are added to appear here.</p>
        <p>
          <Link to="/o/$org/new-project" params={params}>
            Create the first one
          </Link>
        </p>
      </div>
    );
  },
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

const overview = createRoute({
  getParentRoute: () => org,
  path: "/p/$project/overview",
  component: function Route() {
    const { org, project } = overview.useParams();
    return <Overview key={project} org={org} project={project} />;
  },
});
const projectSetup = createRoute({
  getParentRoute: () => org,
  path: "/p/$project/setup",
  component: function Route() {
    const { org, project } = projectSetup.useParams();
    return <ProjectSetup key={project} org={org} project={project} />;
  },
});
const projectTrash = createRoute({
  getParentRoute: () => org,
  path: "/p/$project/trash",
  component: function Route() {
    const { org, project } = projectTrash.useParams();
    return <Trash key={project} org={org} project={project} />;
  },
});
const projectMembers = createRoute({
  getParentRoute: () => org,
  path: "/p/$project/members",
  component: function Route() {
    const { org, project } = projectMembers.useParams();
    return <ProjectMembers key={project} org={org} project={project} />;
  },
});
const projects = createRoute({
  getParentRoute: () => org,
  path: "/projects",
  component: function Route() {
    return <Projects org={projects.useRouteContext().here} />;
  },
});
const clients = createRoute({
  getParentRoute: () => org,
  path: "/clients",
  component: function Route() {
    return <Clients org={clients.useParams().org} />;
  },
});
const client = createRoute({
  getParentRoute: () => org,
  path: "/clients/$client",
  component: function Route() {
    const { client: id } = client.useParams();
    return <ClientPage key={id} org={client.useRouteContext().here} client={id} />;
  },
});
const teams = createRoute({
  getParentRoute: () => org,
  path: "/teams",
  component: function Route() {
    return <Teams org={teams.useRouteContext().here} />;
  },
});

const newProject = createRoute({
  getParentRoute: () => org,
  path: "/new-project",
  component: function Route() {
    return <NewProject org={newProject.useParams().org} />;
  },
});
const people = createRoute({
  getParentRoute: () => org,
  path: "/people",
  component: function Route() {
    return <People org={people.useRouteContext().here} />;
  },
});
const settings = createRoute({
  getParentRoute: () => org,
  path: "/settings",
  loader: async ({ params, context }) => {
    if (!context.here.need) await queries.ensureQueryData(organizationQuery(params.org));
  },
  component: function Route() {
    return <Settings org={settings.useParams().org} />;
  },
});
const audit = createRoute({
  getParentRoute: () => org,
  path: "/audit",
  component: function Route() {
    return <AuditLog org={audit.useParams().org} />;
  },
});

async function signedIn(back: string) {
  try {
    return await queries.ensureQueryData(meQuery);
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) {
      throw redirect({ to: "/sign-in", search: back === "/" ? {} : { back } });
    }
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
  routeTree: root.addChildren([
    signIn,
    signUp,
    checkEmail,
    recover,
    start,
    invitation,
    home,
    inside.addChildren([organizations, account]),
    org.addChildren([
      orgHome,
      projects,
      projectRoute,
      overview,
      projectMembers,
      projectTrash,
      projectSetup,
      newProject,
      people,
      clients,
      client,
      teams,
      settings,
      audit,
    ]),
  ]),
  defaultErrorComponent: Failed,
  defaultNotFoundComponent: () => <Failed error={new ApiError(404, {})} reset={() => {}} />,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

// Ended from another device, or removed: what is on screen must go
whenSessionEnds(() => {
  const { pathname, href } = router.state.location;
  if (!/^\/(o|account|organizations)(\/|$)/.test(pathname)) return;
  void router.navigate({ to: "/sign-in", search: { back: href } }).then(forget);
});

createRoot(document.getElementById("root") as HTMLElement).render(
  <StrictMode>
    <QueryClientProvider client={queries}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
