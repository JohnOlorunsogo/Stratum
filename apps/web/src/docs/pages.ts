/** Every page of the documentation, in the order one would read them. */
import { ai } from "./pages/ai.ts";
import { api } from "./pages/api.ts";
import { auditLog } from "./pages/audit-log.ts";
import { billing } from "./pages/billing.ts";
import { budget } from "./pages/budget.ts";
import { clientPortal } from "./pages/client-portal.ts";
import { clients } from "./pages/clients.ts";
import { comments } from "./pages/comments.ts";
import { dashboard } from "./pages/dashboard.ts";
import { files } from "./pages/files.ts";
import { findingYourWay } from "./pages/finding-your-way.ts";
import { gettingStarted } from "./pages/getting-started.ts";
import { glossary } from "./pages/glossary.ts";
import { howItWorks } from "./pages/how-it-works.ts";
import { importing } from "./pages/import.ts";
import { myWork } from "./pages/my-work.ts";
import { notifications } from "./pages/notifications.ts";
import { organizationSettings } from "./pages/organization-settings.ts";
import { peopleAndTeams } from "./pages/people-and-teams.ts";
import { plan } from "./pages/plan.ts";
import { planning } from "./pages/planning.ts";
import { projectSetup } from "./pages/project-setup.ts";
import { projects } from "./pages/projects.ts";
import { rates } from "./pages/rates.ts";
import { roles } from "./pages/roles.ts";
import { security } from "./pages/security.ts";
import { singleSignOn } from "./pages/single-sign-on.ts";
import { statusDraft } from "./pages/status-draft.ts";
import { tasks } from "./pages/tasks.ts";
import { templates } from "./pages/templates.ts";
import { time } from "./pages/time.ts";
import { timeApprovals } from "./pages/time-approvals.ts";
import { troubleshooting } from "./pages/troubleshooting.ts";
import { views } from "./pages/views.ts";
import { yourAccount } from "./pages/your-account.ts";
import type { DocPage } from "./words.ts";

export const GROUPS: { title: string; about: string; pages: DocPage[] }[] = [
  {
    title: "Start here",
    about: "What Stratum is for, and how to get around in it.",
    pages: [gettingStarted, findingYourWay, yourAccount, notifications],
  },
  {
    title: "Projects and tasks",
    about: "Planning the work, doing it and talking about it.",
    pages: [
      myWork,
      projects,
      statusDraft,
      projectSetup,
      tasks,
      views,
      planning,
      comments,
      files,
      templates,
      importing,
    ],
  },
  {
    title: "Time and money",
    about: "From an hour written down to a line on an invoice.",
    pages: [time, timeApprovals, rates, budget, billing],
  },
  {
    title: "Clients",
    about: "What clients see, and how they approve.",
    pages: [clients, clientPortal],
  },
  {
    title: "Running your organization",
    about: "For owners, administrators and auditors.",
    pages: [
      dashboard,
      peopleAndTeams,
      roles,
      organizationSettings,
      singleSignOn,
      ai,
      plan,
      auditLog,
    ],
  },
  {
    title: "Behind it",
    about: "How it works underneath, and what to do when something does not.",
    pages: [howItWorks, security, api, troubleshooting, glossary],
  },
];

export const PAGES: DocPage[] = GROUPS.flatMap((g) => g.pages);
