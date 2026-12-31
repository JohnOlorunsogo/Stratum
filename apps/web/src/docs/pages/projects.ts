import type { DocPage } from "../words.ts";

export const projects: DocPage = {
  slug: "projects",
  title: "Projects",
  glyph: "projects",
  about:
    "Start a project, say how it is going, decide who is on it, and put it away when it is over.",
  sections: [
    {
      id: "list",
      title: "The list of projects",
      body: [
        "**All projects** in the menu lists every project you may open, with its code, status, health, lead and due date.",
        {
          list: [
            "**Find a project** looks for part of a name, or for the beginning of a code.",
            "**Status** narrows the list. Archived projects are shown only when you choose **Archived**.",
            "**Import tasks from a spreadsheet** leads to [importing](import).",
          ],
        },
        "The projects you belong to are also in the menu, under **Your projects**.",
      ],
    },
    {
      id: "create",
      title: "Start a project",
      who: "Owners and administrators, and members if the organization allows it",
      body: [
        {
          steps: [
            "Choose **New project** in the menu.",
            "Type a **Project name**. A **Code** is suggested from it. It begins every task number, as in `WEB-1`.",
            "Under **Start from**, choose **Nothing, a blank project**, **A template** or **A copy of another project**.",
            "Set the **Start**. With a template or a copy, every date follows from it. Leave it empty to have the tasks without dates.",
            "If the template or copy has roles, choose a person for each under **Who does what**. You can leave **Nobody yet** and decide later.",
            "Choose the **Client** if the work is for one, and **Who can see it**.",
            "Press **Create project**.",
          ],
        },
        "You become the lead of the project. The people you gave tasks to join it as contributors, and are told about their tasks.",
        {
          careful:
            "The code cannot be changed later. It has 2 to 10 letters and numbers, begins with a letter, and no other project of the organization can have the same one.",
        },
        "Whether members may start projects is decided under **New projects** in the [organization settings](organization-settings). Guests never can.",
      ],
    },
    {
      id: "copy",
      title: "Copy a project",
      who: "Everyone who may start projects and can open the one to copy",
      body: [
        "Open the **Overview** of the project and choose **Copy this project**, or choose **A copy of another project** on the form for a new one. The original stays as it is.",
        {
          table: {
            head: ["Comes along", "Stays behind"],
            rows: [
              ["Tasks, subtasks and milestones", "Cancelled tasks and what is in the trash"],
              ["Descriptions, priorities and estimates", "Comments, files and hours"],
              ["Dependencies and the spacing in working days", "Progress. Every task begins anew"],
              ["Statuses, labels and custom fields", "Helpers, and fields that name a person"],
            ],
          },
        },
        "Dates are counted in working days from the new start. Weekends, holidays and the days off of the people you choose are respected. The same people are suggested for the same work, if they are still in the organization.",
        {
          note: "A project with more than 2,000 tasks cannot be copied or saved as a template. To use a plan again and again, [save it as a template](templates#save).",
        },
      ],
    },
    {
      id: "standing",
      title: "Where a project stands",
      body: [
        "The **Overview** tab begins with the figures of the project.",
        {
          terms: [
            [
              "Done",
              "How many of its tasks are done. Cancelled tasks are left out. Of a task with subtasks, only the subtasks count.",
            ],
            [
              "Budget used",
              "How much of the [budget](budget) is spent. Only leads and managers see it.",
            ],
            ["Late", "Tasks that were due before today and are not done."],
            [
              "Waiting for the client",
              "Tasks where it is the client's turn, and milestones and files they are asked to approve. Shown when the project has a client.",
            ],
          ],
        },
        "Below are the milestones, what is late with the longest overdue first, and what waits for the client. Each list shows up to ten.",
      ],
    },
    {
      id: "updates",
      title: "Say how it is going",
      who: "Leads of the project",
      body: [
        {
          steps: [
            "Open **Overview** and go to **How it is going**.",
            "Under **The project is**, choose **On track**, **At risk** or **Off track**.",
            "Write in **Why** what is behind it, in up to 2,000 letters.",
            "Press **Post update**.",
          ],
        },
        "The newest update is the health of the project, in the list of projects too. Everyone who can open the project reads it. The client does not see it in the portal.",
        {
          careful:
            "An update cannot be changed once it is posted. When things change, post the next one. The earlier ones stay below it.",
        },
        "If your organization uses AI, it can write a first draft of this. See [Draft a status with AI](status-draft).",
      ],
    },
    {
      id: "details",
      title: "Change the details",
      who: "Leads of the project",
      body: [
        "Under **Details** on the **Overview** tab, change what you want and press **Save details**. Nothing is saved before that. Everyone else reads the same details there.",
        {
          terms: [
            [
              "Status",
              "**Planned**, **Active**, **On hold** or **Completed**. A new project is planned. When you set it to **Active**, its plan is kept as a baseline to compare later dates with, unless there is one already. See [Planning](planning).",
            ],
            [
              "Lead",
              "The one person named for the project. Only people with the role Lead can be.",
            ],
            [
              "Client",
              "Whom the work is for. Naming a client shows them nothing yet. You invite them from the **Client** tab. See [Clients](clients).",
            ],
            [
              "Start and Due",
              "The dates of the project as a whole. No task moves when you change them.",
            ],
            ["Who can see it", "See [who sees a project](projects#seen-by)."],
          ],
        },
        "If somebody changed the same detail while you were typing, nothing of yours is saved yet. **Use mine** saves yours over theirs. **Keep theirs** drops everything you changed. Changes to different details are joined without asking.",
      ],
    },
    {
      id: "seen-by",
      title: "Who sees a project",
      body: [
        {
          table: {
            head: ["Who can see it", "What it means"],
            rows: [
              [
                "Only people added to it",
                "Nobody else finds it, in the list or in the search. This is how a new project begins",
              ],
              [
                "Everyone in the organization",
                "All members can read it. To change or comment, they have to be added",
              ],
            ],
          },
        },
        "Guests see a project only when they are on it as its client, and then only what was shared with them. A change of who can see a project is on the [audit log](audit-log).",
      ],
    },
    {
      id: "members",
      title: "Members and their roles",
      body: [
        "The **Members** tab lists the people and teams on a project. Each has one role there.",
        {
          table: {
            head: ["Role", "What it may do"],
            rows: [
              [
                "Lead",
                "Everything: runs the project, its details, its setup and its budget, and decides who is on it",
              ],
              [
                "Manager",
                "Plans, assigns and edits every task, approves time, sees the budget and shares with the client",
              ],
              ["Contributor", "Adds tasks and edits their own, comments, adds files and logs time"],
              ["Viewer", "Reads everything and changes nothing"],
              ["Client", "A guest from the client, who sees only what is shared with them"],
            ],
          },
        },
        "These are roles in one project. What somebody may do in the whole organization is another matter. See [Roles](roles).",
      ],
    },
    {
      id: "add-members",
      title: "Add, change and remove members",
      who: "Leads of the project",
      body: [
        {
          steps: [
            "Open the **Members** tab and go to **Add someone**.",
            "Choose a **Person or team** and a **Role**.",
            "Press **Add to project**. They can open the project at once. Stratum does not write to them about it.",
          ],
        },
        {
          list: [
            "A team is added as one. Whoever joins the team later gets its role too, and whoever leaves the team loses it.",
            "Someone who is on the project both alone and through a team has the stronger of the two roles.",
            "To change a role, choose another one in the table. It counts at once.",
            "**Remove** takes away what the role gave them, at once. Tasks they own stay theirs until somebody takes them.",
            "Anyone can press **Leave**. Only a lead can add them again.",
          ],
        },
        {
          note: "A project always needs a person as its lead. A team does not count. Before the last lead goes, make somebody else one. If the lead named in the details stops being one, the person who has been a lead the longest takes that place.",
        },
        "People of a client are not added here. They are invited from the **Client** tab.",
      ],
    },
    {
      id: "take-access",
      title: "Projects closed to administrators",
      who: "Owners and administrators",
      body: [
        "Private projects are private for administrators too. **For administrators**, at the foot of **All projects**, lists the private projects you are not on and those that nobody leads. You see only their names and leads.",
        "**Take access** makes you a lead of the project. You may be asked to confirm that it is you. The other leads can see that you did it, and it goes on the audit log.",
      ],
    },
    {
      id: "archive",
      title: "Archive a project",
      who: "Leads of the project",
      body: [
        "Archive a project when its work is over. Open **Setup** and press **Archive project**.",
        {
          list: [
            "Everyone on it can still read it, and nobody can change it.",
            "Its tasks leave **My Work**, and no reminders come for them.",
            "It is listed under **All projects** when you choose the status **Archived**.",
          ],
        },
        "**Take out of the archive**, in the same place, makes it a working project again.",
      ],
    },
    {
      id: "delete",
      title: "Delete a project, and bring it back",
      who: "Leads delete. Leads and administrators restore",
      body: [
        "Deleting is for something that should not exist. Open **Setup** and press **Delete project**. From then on nobody can open it.",
        "For 30 days it waits under **Deleted projects**, at the foot of **All projects**. Press **Restore** and it is back, with the members it had.",
        {
          careful:
            "After 30 days the project is removed for good, with its tasks, comments and files. Only approved time and expenses are kept, because they are records of what was worked and spent.",
        },
        "To keep a copy first, use **Export project** in **Setup**. It saves a ZIP file with the tasks and their history.",
      ],
    },
    {
      id: "trash",
      title: "The trash of a project",
      who: "Leads, managers and contributors",
      body: [
        "Deleted tasks wait in the **Trash** tab for 30 days. Leads and managers see all of them. Contributors see what they deleted themselves.",
        "**Restore** puts a task back as it was, together with the subtasks that were deleted along with it. If the task it was part of is gone, it comes back as a task of its own. While the project is archived, nothing can be restored.",
        {
          careful:
            "After 30 days a task is removed for good, with its history, comments and files. Files that a client has decided on stay with the project.",
        },
        "Files and comments do not go to the trash. When you delete one of them, it is gone at once.",
      ],
    },
  ],
};
