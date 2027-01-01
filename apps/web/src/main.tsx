import "@stratum/ui/styles.css";
import "./app.css";
import { ApiError } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { isMonday, mondayOf } from "@stratum/shared/weeks";
import { Button, Notice } from "@stratum/ui";
import { hasScene, Scene, type SceneName } from "@stratum/ui/art";
import { QueryClientProvider } from "@tanstack/react-query";
import {
  createRootRoute,
  createRoute,
  createRouter,
  type ErrorComponentProps,
  isRedirect,
  Outlet,
  RouterProvider,
  redirect,
  useParams,
} from "@tanstack/react-router";
import { lazy, StrictMode, Suspense, useContext, useState } from "react";
import { createRoot } from "react-dom/client";
import { Account } from "./account.tsx";
import { forget, loadProject, meQuery, organizationQuery, projectsQuery, queries } from "./data.ts";
import { tokenFor } from "./emailed.ts";
import { Invitation, Recover, Start } from "./enrol.tsx";
import { onlyForApp } from "./for-app.ts";
import { isShow, type Look, readLook, type Show } from "./look.ts";
import { MyWork } from "./my-work.tsx";
import { Organizations } from "./organizations.tsx";
import { InMain } from "./parts.tsx";
import { planQuery } from "./plan.ts";
import { boardQuery, calendarQuery, ganttQuery, Loading, ProjectPage } from "./project.tsx";
import { Projects } from "./projects.tsx";
// Not loaded by itself: the first letters after its key would be lost
import { Search } from "./search.tsx";
import { whenSessionEnds } from "./session.ts";
import { Gate, Inside } from "./shell.tsx";
import { AskRecovery, CheckEmail, SignIn, SignUp } from "./sign-in.tsx";
import { FindSso } from "./sso.tsx";

// Screens that are opened now and then come when they are, so the first one opens sooner
const Docs = lazy(() => import("./docs/docs.tsx").then((m) => ({ default: m.Docs })));
const Files = lazy(() => import("./files.tsx").then((m) => ({ default: m.Files })));
const Activity = lazy(() => import("./activity.tsx").then((m) => ({ default: m.Activity })));
const Approvals = lazy(() => import("./approvals.tsx").then((m) => ({ default: m.Approvals })));
const AuditLog = lazy(() => import("./audit.tsx").then((m) => ({ default: m.AuditLog })));
const Billing = lazy(() => import("./billing.tsx").then((m) => ({ default: m.Billing })));
const Budget = lazy(() => import("./budget.tsx").then((m) => ({ default: m.Budget })));
const Clients = lazy(() => import("./clients.tsx").then((m) => ({ default: m.Clients })));
const ClientPage = lazy(() => import("./clients.tsx").then((m) => ({ default: m.ClientPage })));
const Dashboard = lazy(() => import("./dashboard.tsx").then((m) => ({ default: m.Dashboard })));
const Import = lazy(() => import("./import.tsx").then((m) => ({ default: m.Import })));
const MyTime = lazy(() => import("./my-time.tsx").then((m) => ({ default: m.MyTime })));
const NewProject = lazy(() => import("./new-project.tsx").then((m) => ({ default: m.NewProject })));
const NoticeSettings = lazy(() =>
  import("./notice-settings.tsx").then((m) => ({ default: m.NoticeSettings })),
);
const Notifications = lazy(() =>
  import("./notifications.tsx").then((m) => ({ default: m.Notifications })),
);
const Overview = lazy(() => import("./overview.tsx").then((m) => ({ default: m.Overview })));
const People = lazy(() => import("./people.tsx").then((m) => ({ default: m.People })));

const Phone = lazy(() => import("./phone.tsx").then((m) => ({ default: m.Phone })));
const ProjectMembers = lazy(() =>
  import("./project-members.tsx").then((m) => ({ default: m.ProjectMembers })),
);
const ProjectSetup = lazy(() =>
  import("./project-setup.tsx").then((m) => ({ default: m.ProjectSetup })),
);
const Rates = lazy(() => import("./rates.tsx").then((m) => ({ default: m.Rates })));
const ClientTab = lazy(() => import("./client-tab.tsx").then((m) => ({ default: m.ClientTab })));
const Portal = lazy(() => import("./portal.tsx").then((m) => ({ default: m.Portal })));
const PortalHome = lazy(() => import("./portal.tsx").then((m) => ({ default: m.PortalHome })));
const ApiKeys = lazy(() => import("./api-keys.tsx").then((m) => ({ default: m.ApiKeys })));
const ApiPage = lazy(() => import("./api-page.tsx").then((m) => ({ default: m.ApiPage })));
const OurPlan = lazy(() => import("./our-plan.tsx").then((m) => ({ default: m.OurPlan })));
const AiPage = lazy(() => import("./ai-page.tsx").then((m) => ({ default: m.AiPage })));
const Settings = lazy(() => import("./settings.tsx").then((m) => ({ default: m.Settings })));
const Teams = lazy(() => import("./teams.tsx").then((m) => ({ default: m.Teams })));
const Templates = lazy(() => import("./templates.tsx").then((m) => ({ default: m.Templates })));
const Trash = lazy(() => import("./trash.tsx").then((m) => ({ default: m.Trash })));

/** A new version replaces those files. A page opened before then has to start again to find them,
 * but not over and over when the server is simply gone. */
addEventListener("vite:preloadError", () => {
  const last = Number(sessionStorage.getItem("restarted") ?? 0);
  if (Date.now() - last < 60_000) return;
  sessionStorage.setItem("restarted", String(Date.now()));
  location.reload();
});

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
const apiPage = createRoute({
  getParentRoute: () => root,
  path: "/api",
  component: function Route() {
    return (
      <Suspense fallback={<Loading what="the page" />}>
        <ApiPage />
      </Suspense>
    );
  },
});
const docs = createRoute({
  getParentRoute: () => root,
  path: "/docs",
  component: function Route() {
    return (
      <Suspense fallback={<Loading what="the documentation" />}>
        <Docs slug={useParams({ strict: false }).page} />
      </Suspense>
    );
  },
});
// The same screen, so the list beside it stays as it is from page to page
const docsPage = createRoute({ getParentRoute: () => docs, path: "/$page" });
const singleSignOn = createRoute({
  getParentRoute: () => root,
  path: "/single-sign-on",
  validateSearch: (s: Record<string, unknown>): { back?: string } => text(s, "back"),
  component: FindSso,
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

const phone = createRoute({
  getParentRoute: () => root,
  path: "/phone",
  validateSearch: (
    s: Record<string, unknown>,
  ): { challenge?: string; state?: string; problem?: string } => ({
    ...text(s, "problem"),
    ...text(s, "challenge"),
    ...text(s, "state"),
  }),
  beforeLoad: async ({ location, search }) => {
    try {
      await signedIn(location.href);
    } catch (e) {
      if (isRedirect(e)) onlyForApp(search.state);
      throw e;
    }
  },
  component: Phone,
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
    // Clients have pages of their own
    const place = location.pathname.split("/")[3] ?? "";
    if (here.role === "guest" && !here.need && !["portal", "notifications"].includes(place))
      throw redirect({ to: "/o/$org/portal", params });
    return { here };
  },
  loader: async ({ params, context }) => {
    if (!context.here.need && context.here.role !== "guest")
      await queries.ensureQueryData(projectsQuery(params.org));
  },
  component: Gate,
});

const orgHome = createRoute({
  getParentRoute: () => org,
  path: "/",
  component: function Route() {
    const { org: id } = org.useParams();
    return <MyWork key={id} org={id} />;
  },
});

const dashboard = createRoute({
  getParentRoute: () => org,
  path: "/dashboard",
  validateSearch: (s: Record<string, unknown>): { see?: "administrators" } =>
    s.see === "administrators" ? { see: s.see } : {},
  component: function Route() {
    const { org: id } = dashboard.useParams();
    const { see } = dashboard.useSearch();
    const { role } = dashboard.useRouteContext().here;
    return (
      <Dashboard
        key={`${id} ${see}`}
        org={id}
        owns={role === "owner"}
        asAdministrator={see === "administrators"}
      />
    );
  },
});

interface ProjectSearch {
  task?: string;
  /** One of the comments on that task. */
  comment?: string;
  show?: Show;
  /** A saved view. */
  view?: string;
  /** What someone changed since they opened it. */
  look?: Look;
}
const projectRoute = createRoute({
  getParentRoute: () => org,
  path: "/p/$project",
  validateSearch: (s: Record<string, unknown>): ProjectSearch => ({
    ...text(s, "task"),
    ...text(s, "comment"),
    ...text(s, "view"),
    ...(s.look === undefined ? {} : { look: readLook(s.look) }),
    ...(isShow(s.show) ? { show: s.show } : {}),
  }),
  loaderDeps: ({ search }) => ({ show: search.show }),
  loader: ({ params, context, deps }) => {
    if (context.here.need) return;
    // Not waited for: the page shows each part as it comes
    loadProject(params.org, params.project);
    if (deps.show === "board") void queries.prefetchQuery(boardQuery);
    if (deps.show === "gantt") void queries.prefetchQuery(ganttQuery);
    if (deps.show === "calendar") void queries.prefetchQuery(calendarQuery);
    if (deps.show === "gantt" || deps.show === "calendar")
      void queries.prefetchQuery(planQuery(params.org, params.project));
  },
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
const projectFiles = createRoute({
  getParentRoute: () => org,
  path: "/p/$project/files",
  validateSearch: (s: Record<string, unknown>): { file?: string; comment?: string } => ({
    ...text(s, "file"),
    ...text(s, "comment"),
  }),
  component: function Route() {
    const { org, project } = projectFiles.useParams();
    const search = projectFiles.useSearch();
    return <Files key={project} {...{ org, project, ...search }} />;
  },
});
const projectActivity = createRoute({
  getParentRoute: () => org,
  path: "/p/$project/activity",
  validateSearch: (s: Record<string, unknown>): { comment?: string } => text(s, "comment"),
  component: function Route() {
    const { org, project } = projectActivity.useParams();
    const { comment } = projectActivity.useSearch();
    return <Activity key={project} org={org} project={project} comment={comment} />;
  },
});
const projectClient = createRoute({
  getParentRoute: () => org,
  path: "/p/$project/client",
  component: function Route() {
    const { org, project } = projectClient.useParams();
    return <ClientTab key={project} org={org} project={project} />;
  },
});
const portals = createRoute({
  getParentRoute: () => org,
  path: "/portal",
  component: function Route() {
    return <PortalHome org={portals.useParams().org} />;
  },
});
const portal = createRoute({
  getParentRoute: () => org,
  path: "/portal/$project",
  validateSearch: (
    s: Record<string, unknown>,
  ): { task?: string; file?: string; comment?: string } => ({
    ...text(s, "task"),
    ...text(s, "file"),
    ...text(s, "comment"),
  }),
  component: function Route() {
    const { org, project } = portal.useParams();
    return <Portal key={project} {...{ org, project }} {...portal.useSearch()} />;
  },
});
const projectBudget = createRoute({
  getParentRoute: () => org,
  path: "/p/$project/budget",
  component: function Route() {
    const { org, project } = projectBudget.useParams();
    return <Budget key={project} org={org} project={project} />;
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
const search = createRoute({
  getParentRoute: () => org,
  path: "/search",
  validateSearch: (s: Record<string, unknown>): { q?: string } =>
    // The router reads a number as a number
    typeof s.q === "number" ? { q: String(s.q) } : text(s, "q"),
  component: function Route() {
    const { org: id } = search.useParams();
    const { q } = search.useSearch();
    return <Search key={id} org={id} q={q ?? ""} />;
  },
});
const notifications = createRoute({
  getParentRoute: () => org,
  path: "/notifications",
  component: function Route() {
    const { org: id } = notifications.useParams();
    return <Notifications key={id} org={id} />;
  },
});
const noticeSettings = createRoute({
  getParentRoute: () => org,
  path: "/notifications/settings",
  component: function Route() {
    const { org: id } = noticeSettings.useParams();
    return <NoticeSettings key={id} org={id} />;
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
const time = createRoute({
  getParentRoute: () => org,
  path: "/time",
  validateSearch: (s: Record<string, unknown>): { week?: string } =>
    isMonday(s.week) ? { week: s.week } : {},
  component: function Route() {
    const { week } = time.useSearch();
    return <MyTime org={time.useParams().org} week={week ?? mondayOf(today())} />;
  },
});
const approvals = createRoute({
  getParentRoute: () => org,
  path: "/approvals",
  component: function Route() {
    return <Approvals org={approvals.useParams().org} />;
  },
});
const billing = createRoute({
  getParentRoute: () => org,
  path: "/billing",
  component: function Route() {
    return <Billing org={billing.useParams().org} />;
  },
});
const rates = createRoute({
  getParentRoute: () => org,
  path: "/rates",
  component: function Route() {
    return <Rates org={rates.useRouteContext().here} />;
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
  validateSearch: (
    s: Record<string, unknown>,
  ): { template?: string; version?: string; copy?: string } => ({
    ...text(s, "template"),
    ...text(s, "version"),
    ...text(s, "copy"),
  }),
  component: function Route() {
    const { template, version, copy } = newProject.useSearch();
    return (
      <NewProject
        key={`${template} ${version} ${copy}`}
        org={newProject.useParams().org}
        template={template}
        version={version}
        copy={copy}
      />
    );
  },
});
const templates = createRoute({
  getParentRoute: () => org,
  path: "/templates",
  validateSearch: (s: Record<string, unknown>): { field?: string } => text(s, "field"),
  component: function Route() {
    const { field } = templates.useSearch();
    return <Templates org={templates.useRouteContext().here} field={field} />;
  },
});
const importing = createRoute({
  getParentRoute: () => org,
  path: "/import",
  validateSearch: (s): { project?: string } =>
    typeof s.project === "string" ? { project: s.project } : {},
  component: function Route() {
    const { project } = importing.useSearch();
    return <Import org={importing.useParams().org} project={project} />;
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
const aiPage = createRoute({
  getParentRoute: () => org,
  path: "/ai",
  component: function Route() {
    const { org: id } = aiPage.useParams();
    return <AiPage key={id} org={id} />;
  },
});
const apiKeys = createRoute({
  getParentRoute: () => org,
  path: "/api-keys",
  component: function Route() {
    const { org: id } = apiKeys.useParams();
    return <ApiKeys key={id} org={id} />;
  },
});
const ourPlan = createRoute({
  getParentRoute: () => org,
  path: "/plan",
  validateSearch: (s: Record<string, unknown>): { paid?: 1; closed?: 1 } => ({
    ...(s.paid ? { paid: 1 } : {}),
    ...(s.closed ? { closed: 1 } : {}),
  }),
  component: function Route() {
    const { org: id } = ourPlan.useParams();
    const { paid, closed } = ourPlan.useSearch();
    return <OurPlan key={id} org={id} back={paid ? "paid" : closed ? "closed" : undefined} />;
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
  const scene: SceneName = missing ? "gone" : "problem";
  const Main = useContext(InMain) ? "div" : "main";
  return (
    <Main className="failed-page">
      <div className="empty-state">
        {hasScene(scene) && (
          <div className="empty-art" aria-hidden="true">
            <Scene name={scene} />
          </div>
        )}
        <h1>{missing ? "Nothing here" : "This page did not load"}</h1>
        <div className="empty-words">
          {missing ? (
            <p>It may have been removed, or you may not have access to it.</p>
          ) : (
            <Notice tone="problem">
              <p>The server did not answer as expected. What you saved before is safe.</p>
            </Notice>
          )}
        </div>
        <Button onPress={missing ? () => location.assign("/") : reset}>
          {missing ? "Go to your projects" : "Try again"}
        </Button>
      </div>
    </Main>
  );
}

const router = createRouter({
  routeTree: root.addChildren([
    signIn,
    singleSignOn,
    signUp,
    apiPage,
    docs.addChildren([docsPage]),
    checkEmail,
    recover,
    start,
    invitation,
    home,
    phone,
    inside.addChildren([organizations, account]),
    org.addChildren([
      orgHome,
      dashboard,
      projects,
      search,
      notifications,
      noticeSettings,
      projectRoute,
      overview,
      projectMembers,
      projectFiles,
      projectActivity,
      projectClient,
      portals,
      portal,
      projectBudget,
      projectTrash,
      projectSetup,
      importing,
      newProject,
      templates,
      people,
      clients,
      client,
      teams,
      time,
      approvals,
      billing,
      rates,
      settings,
      aiPage,
      ourPlan,
      apiKeys,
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
