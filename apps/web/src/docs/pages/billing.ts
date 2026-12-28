import type { DocPage } from "../words.ts";

export const billing: DocPage = {
  slug: "billing",
  title: "Billing",
  glyph: "billing",
  about: "Handing approved time and expenses over for invoicing, each exactly once.",
  sections: [
    {
      id: "what",
      title: "What billing does",
      body: [
        "**Billing** collects approved, billable time and expenses, and puts them into a file for whoever writes your invoices. What is in an export counts as billed, so no later export has it again.",
        "Stratum does not write or send invoices to your clients, and does not know whether they paid. Clients see nothing of this page.",
        {
          note: "Billing itself is on every plan. But time has to be approved first, and that needs the trial, Business or Enterprise. On the Team plan, only expenses and time that was approved earlier get here. See [Your plan](plan).",
        },
      ],
    },
    {
      id: "who",
      title: "Who may bill",
      who: "Leads and managers of a project",
      body: [
        "You find under **To bill** the projects that you lead or manage. For everyone else the page is empty, also for owners and administrators who have no such role on a project.",
        "Under **Exports** you see an export only if you lead or manage every project in it. If one of its projects was deleted, owners and administrators can still see it.",
      ],
    },
    {
      id: "ready",
      title: "What is ready to bill",
      body: [
        "Choose a day in **Up to and including**. The list then holds everything up to that day that was not exported before. There is no first day to choose: older hours that were approved late come along, so nothing is forgotten.",
        "Each project shows its approved hours, its expenses and the amount. These cases need a look:",
        {
          terms: [
            [
              "Not approved yet",
              "That time is not in the amount. [Approve it](time-approvals) first if it belongs on this bill. Otherwise it comes with a later export.",
            ],
            [
              "Has no rate",
              "The project cannot be ticked until every approved hour has a [rate](rates). Otherwise those hours would go out unpaid and unnoticed.",
            ],
            [
              "At a fixed price",
              "The hours are exported at zero, for the record. The agreed price is not in the file. Expenses are, at what they cost.",
            ],
          ],
        },
        "Projects that are **Not billed** do not appear.",
      ],
    },
    {
      id: "export",
      title: "Making an export",
      who: "Leads and managers of a project",
      body: [
        {
          steps: [
            "Open **Billing** and set **Up to and including**, for example to the last day of the month.",
            "Every project that is ready is ticked. Untick those you want to bill another time.",
            "Check the sum. Projects in different currencies are added up separately.",
            "Press **Export for billing**.",
            "Download the file below, under **Exports**.",
          ],
        },
        {
          careful:
            "The export marks all of it as billed at once, also if you never download the file. If you did not mean it, [cancel the export](billing#cancel).",
        },
      ],
    },
    {
      id: "download",
      title: "The files",
      body: [
        "Each export can be downloaded as often as you like, in two forms. Both are CSV files, which open in any spreadsheet.",
        {
          table: {
            head: ["Button", "What a line is", "Columns"],
            rows: [
              [
                "**Download**",
                "All hours of one project at one rate, or its expenses",
                "Client, project code, project, kind, hours, rate, amount, currency",
              ],
              [
                "**Every entry**",
                "One time entry or one expense",
                "The same, and also date, person and note",
              ],
            ],
          },
        },
        "The kind is **Time**, **Time, fixed price** or **Expense**. Hours are decimal numbers: an hour and a half is `1.5000`. The note is what the person wrote, so read it before you pass the file on to a client.",
      ],
    },
    {
      id: "locked",
      title: "What is locked afterwards",
      body: [
        {
          list: [
            "Hours, rates and amounts on the export stay as they were, also when rates change later.",
            "The approval of a billed expense cannot be taken back.",
            "Approved time was locked already. It can still be [corrected](time#correct).",
          ],
        },
        "A correction of billed time does not change the old export. Once it is approved, the difference is on the next one, at the same rate. If it takes hours away, the amount is negative and lowers that bill.",
      ],
    },
    {
      id: "cancel",
      title: "Cancelling an export",
      who: "Leads and managers of all its projects",
      body: [
        "Press **Cancel** beside the export, and then **Cancel export**. Everything on it can be billed again. The export stays in the list, marked **Cancelled**, and can still be downloaded.",
        {
          careful:
            "Do this only if no invoice was sent from it. Otherwise the client is billed twice for the same work.",
        },
        "If a later export holds a correction of something on this one, cancel the later one first.",
      ],
    },
    {
      id: "month",
      title: "A month, from start to end",
      body: [
        {
          steps: [
            "Everyone submits the last week of the month in **My time**.",
            "Leads and managers decide on it under **Approvals**, and approve expenses on the **Budget** page of each project.",
            "In **Billing**, set the last day of the month. Look for time that is not approved or has no rate.",
            "Press **Export for billing** and download the file.",
            "Write the invoices from it, and add agreed fixed prices.",
          ],
        },
        "Making and cancelling exports is kept on the [audit log](audit-log).",
        {
          note: "When the plan of the organization has ended, you can still export what is ready, but nothing more can be approved.",
        },
      ],
    },
  ],
};
