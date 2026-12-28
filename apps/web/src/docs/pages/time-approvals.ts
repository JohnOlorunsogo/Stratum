import type { DocPage } from "../words.ts";

export const timeApprovals: DocPage = {
  slug: "time-approvals",
  title: "Approving time",
  glyph: "approvals",
  about: "Looking at the weeks people submit, approving them, returning them and correcting them.",
  sections: [
    {
      id: "who",
      title: "Who approves",
      who: "Leads and managers of a project",
      body: [
        "Time is approved by project. When someone submits a week, each project gets its own part, and any lead or manager of that project can decide on it. The first one to decide does so for all.",
        "Being an owner or administrator of the organization is not enough. What counts is the role on the project.",
        {
          note: "Nobody approves their own time. A week of your own still shows on the list, with **Someone else has to approve your own**. So a project whose lead also works on it needs a second lead or a manager.",
        },
        "There is one exception. If you are the only person in the whole organization who leads or manages any project, you may approve your own weeks.",
        {
          note: "Approval of hours belongs to the trial and to the Business and Enterprise plans. On the Team plan weeks can be neither submitted nor approved. See [Your plan](plan).",
        },
      ],
    },
    {
      id: "list",
      title: "What waits for you",
      who: "Leads and managers of a project",
      body: [
        "**Approvals** in the menu lists every week that waits on projects you lead or manage, the oldest week first. The number in the menu counts those that you can decide on.",
        "Each line shows the person, the project, the week, the hours, and how many of them are billable. You are also notified when a week is submitted, unless you turned that off in your [notification settings](notifications).",
      ],
    },
    {
      id: "approve",
      title: "Approving a week",
      who: "Leads and managers of a project",
      body: [
        {
          steps: [
            "Press **Review** beside the week. A window opens with every entry: how long, on what, the note, the day, and whether it is billable.",
            "Read it.",
            "Press **Approve**.",
          ],
        },
        "The person is told. The entries are locked, and each keeps the [rate](rates) that applies to it at this moment. A rate you change later does not touch them.",
        "If an hour has no rate yet, you can approve it all the same. It takes the first rate that comes to fit it. Until then the project cannot be [exported for billing](billing#ready).",
        {
          careful:
            "An approval cannot be taken back. What was wrong is put right with [a correction](time-approvals#correct).",
        },
        "You approve what you have read. If the week changed while the window was open, Stratum refuses the approval and shows you the new state.",
      ],
    },
    {
      id: "return",
      title: "Returning a week",
      who: "Leads and managers of a project",
      body: [
        {
          steps: [
            "Press **Review**, then **Return**.",
            "Write **What should change**. This is required.",
            "Press **Return** once more.",
          ],
        },
        "All entries of that project in that week are open again for the person, and your words stand above their week. They change what is needed and submit again. Other projects in the same week are not affected.",
        {
          note: "The time of someone who has left the organization cannot be returned, because nobody could change it. Approve it, then correct it.",
        },
      ],
    },
    {
      id: "withdrawn",
      title: "When a week disappears from the list",
      body: [
        "People can take back a week that nobody has decided on, to change it. It leaves your list and comes again when they submit it. If you had it open, the window says **This week was withdrawn or decided meanwhile**.",
      ],
    },
    {
      id: "correct",
      title: "Correcting approved time",
      who: "Leads and managers of a project",
      body: [
        "Everyone can correct their own approved time from [their week](time#correct). As a lead or manager you can also correct the time of others.",
        {
          steps: [
            "Open the task the time was spent on, and choose the **Time** tab.",
            "Press **Correct** beside the approved entry.",
            "Write what **It should have been**, or `0` to take it away.",
            "Set **Billable to the client**, give a **Reason** and press **Save correction**.",
          ],
        },
        "The approved entry stays. The difference is added as a new entry on the same day, at the same rate, and waits under **Approvals** at once. It has to be approved before it counts for billing.",
        "If a correction is wrong too, correct the original entry again. A correction itself cannot be corrected.",
        {
          note: "Time that was written on the project as a whole, without a task, can only be corrected by the person whose time it is.",
        },
      ],
    },
    {
      id: "expenses",
      title: "Expenses",
      who: "Leads and managers of a project",
      body: [
        "Expenses do not go through the weekly approval. They are approved one by one on the **Budget** page of the project. See [Approving expenses](budget#approve-expenses).",
      ],
    },
    {
      id: "record",
      title: "What is recorded",
      body: [
        "Approving a week, returning it, and correcting the time of somebody else are kept on the [audit log](audit-log), with who did it and when.",
      ],
    },
  ],
};
