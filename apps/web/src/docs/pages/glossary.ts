import type { DocPage } from "../words.ts";

export const glossary: DocPage = {
  slug: "glossary",
  title: "Words we use",
  glyph: "list",
  about: "What the words on the screens mean, each in a sentence or two.",
  sections: [
    {
      id: "people",
      title: "People and access",
      body: [
        {
          terms: [
            ["Organization", "Your firm in Stratum. Everything belongs to exactly one."],
            [
              "Owner, administrator, member",
              "The three roles a colleague can have in an organization. See [Who can do what](roles).",
            ],
            ["Guest", "Someone from a client. Guests see the [client portal](client-portal) only."],
            [
              "Extra",
              "Something a person may do on top of their role, such as reading the audit log.",
            ],
            ["Team", "A named group of colleagues that can be added to a project together."],
            [
              "Lead, manager, contributor, viewer",
              "The roles in a project, from running it to only reading along.",
            ],
            [
              "Passkey",
              "A way to sign in with your fingerprint, face or device code instead of a password.",
            ],
          ],
        },
      ],
    },
    {
      id: "work",
      title: "Work",
      body: [
        {
          terms: [
            ["Project", "A piece of work with a plan, people and often a client and a budget."],
            ["Code", "The short name of a project, such as `WEB`. It begins every task number."],
            ["Task", "One thing to do. It has one owner, and may have people who help."],
            ["Subtask", "A task that is part of another."],
            ["Milestone", "A day that matters, without work of its own."],
            [
              "Status",
              "Where a task stands. Projects name their own, and each belongs to one of the kinds Backlog, Ready, Active, Done and Cancelled.",
            ],
            ["Dependency", "One task has to wait for another."],
            ["Baseline", "The plan as it was on some day, kept to compare with."],
            ["View", "A way to look at tasks, with its filters and order, saved under a name."],
            ["Template", "A plan to start new projects from."],
            ["Health", "How a project is doing, in the judgement of those who run it."],
          ],
        },
      ],
    },
    {
      id: "money",
      title: "Time and money",
      body: [
        {
          terms: [
            ["Time entry", "Hours one person spent on one task on one day."],
            ["Timesheet", "All entries of one person in one week, approved together."],
            ["Billable", "Can be charged to the client."],
            ["Rate", "What an hour costs the client, by person, by job role or for everyone."],
            ["Job role", "What someone works as, such as Designer. It decides which rate counts."],
            ["Rate card", "A list of rates, for the whole firm, a client or a project."],
            ["Expense", "Money spent on a project that is not an hour."],
          ],
        },
      ],
    },
    {
      id: "clients",
      title: "Clients",
      body: [
        {
          terms: [
            ["Client", "The firm you work for. A project can have one."],
            ["Portal", "What people of a client see when they sign in."],
            ["Shared", "Visible to the client. Everything else stays inside your firm."],
            [
              "Approval round",
              "One time a client was asked to approve something, with their answer.",
            ],
          ],
        },
      ],
    },
  ],
};
