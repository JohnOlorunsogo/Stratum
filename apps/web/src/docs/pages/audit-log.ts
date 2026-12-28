import type { DocPage } from "../words.ts";

export const auditLog: DocPage = {
  slug: "audit-log",
  title: "Audit log",
  glyph: "audit",
  about: "Who did what in the organization, and when. A record that can only grow.",
  sections: [
    {
      id: "who",
      title: "Who can read it",
      who: "People with Auditor",
      body: [
        "**Audit log** is in the menu only for people an owner allowed **Auditor**, see [Give someone a role](people-and-teams#roles). Being an owner is not enough by itself. Whoever creates an organization starts with it. Nobody can give it to themselves: **Manage** is not there beside your own name.",
      ],
    },
    {
      id: "record",
      title: "What a record says",
      body: [
        {
          list: [
            "What happened, and to whom or what.",
            "Who did it. For a program, the name of its [API key](api#keys) is shown.",
            "When, in your own time zone.",
            "From which device and network address.",
            "Small details, such as the role someone had before.",
          ],
        },
        "It never holds what people wrote. The text of comments and the names of files are left out on purpose.",
      ],
    },
    {
      id: "actions",
      title: "What is recorded",
      body: [
        {
          terms: [
            [
              "Signing in",
              "Signing in and failing to, sessions that end, ways to sign in added and removed, new recovery codes, and resets.",
            ],
            [
              "People",
              "Invitations, requests to join, members added, changed, removed and let back in, ownership handed over, and teams.",
            ],
            [
              "The organization",
              "Settings, domains, calendars, single sign-on, the plan, API keys, and closing.",
            ],
            ["Support", "When it was allowed to look, each time it looked, and when that ended."],
            [
              "Projects",
              "Members, who can see it, access taken by an administrator, the archive, deleting, restoring and exporting. Also clients, templates, and tasks deleted or restored.",
            ],
            [
              "Time and money",
              "Time or an expense of someone else corrected, weeks and expenses approved or returned, job roles, rates, budgets, and billing exports.",
            ],
            [
              "Clients and files",
              "What was shared or no longer shared, approvals asked and decided, files deleted or blocked by the virus check, and comments of others deleted.",
            ],
            [
              "Exports",
              "The audit log itself, and every export of everything, with each download.",
            ],
          ],
        },
        "Everyday work, such as moving a task or writing a comment, is not here. The [history of a task](tasks) shows that.",
      ],
    },
    {
      id: "filter",
      title: "Find something",
      who: "People with Auditor",
      body: [
        {
          terms: [
            ["Person", "Who did it. **Everyone** shows all."],
            ["Action", "One kind of action. **Everything** shows all."],
            ["From and To", "Days in your own time zone. Both days are included."],
          ],
        },
        "The filters work together. The newest records come first. **Show older** adds the next ones.",
      ],
    },
    {
      id: "export",
      title: "Export it",
      who: "People with Auditor",
      body: [
        "**Export CSV** saves what the filters show, up to the newest 50,000 records. For more, export one period after another with **From** and **To**. Times in the file are in UTC.",
        "The export is recorded in the log as well. It still works after your plan has ended.",
      ],
    },
    {
      id: "unchanged",
      title: "Why you can rely on it",
      body: [
        "Records are only ever added. Nobody can change or remove one: not an owner, and not through a program.",
        "Each record carries a seal made from the one before it. If one were changed or taken out, the seals after it would no longer fit. The whole chain is checked every day.",
      ],
    },
    {
      id: "how-long",
      title: "How long it is kept",
      body: [
        "As long as the organization exists, nothing is removed from its log. After an organization was [closed](organization-settings#close) and deleted, its log is kept for one more year, or 7 years if it was on the Enterprise plan.",
      ],
    },
  ],
};
