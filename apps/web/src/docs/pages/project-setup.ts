import type { DocPage } from "../words.ts";

export const projectSetup: DocPage = {
  slug: "project-setup",
  title: "Setting up a project",
  glyph: "setup",
  about:
    "The Setup tab of a project: its statuses, working days, fields and labels, and how to export, archive or delete it.",
  sections: [
    {
      id: "who",
      title: "Who may change what",
      body: [
        "The **Setup** tab is for leads and managers of the project. Others do not see it. Everything here belongs to this one project, and other projects stay as they are.",
        {
          table: {
            head: ["Part", "Lead", "Manager"],
            rows: [
              ["Labels", "Yes", "Yes"],
              ["Statuses", "Yes", "No"],
              ["Working days", "Yes", "No"],
              ["Fields", "Yes", "No"],
              ["Export", "Yes", "No"],
              ["Archive", "Yes", "No"],
              ["Delete", "Yes", "No"],
            ],
          },
        },
        "The name, dates, client and lead of a project are on its **Overview** tab, and its people on **Members**. See [Projects](projects). To begin new projects with the same setup, make [a template](templates).",
      ],
    },
    {
      id: "statuses",
      title: "Statuses",
      who: "Leads",
      body: [
        "Statuses say how far a task is. They are the columns of the board, in the order you see here. A project can have up to 30.",
        {
          steps: [
            "Type a name under **New status**.",
            "Choose its **Kind**. This is what the status means, whatever you call it.",
            "Press **Add status**. It takes its place after the last one of its kind.",
          ],
        },
        {
          table: {
            head: ["Kind", "Use it for"],
            rows: [
              ["Backlog", "Work that is not planned yet"],
              ["Ready", "Work that can be started"],
              ["Active", "Work that is being done, waiting for review included"],
              ["Done", "Work that is finished"],
              ["Cancelled", "Work that will not happen"],
            ],
          },
        },
        "The arrows beside a status move it up or down. On the board that is left or right, for everyone. New tasks get the first status in the list that is of the kind Backlog, Ready or Active.",
        "**Rename** changes the name on every task that has the status. Two statuses cannot have the same name.",
        {
          note: "The kind of a status cannot be changed later. Add a new status of the right kind, then remove the old one and send its tasks to the new one.",
        },
      ],
    },
    {
      id: "remove-status",
      title: "Removing a status",
      who: "Leads",
      body: [
        {
          steps: [
            "Press **Remove** beside the status.",
            "Choose a status under **Its tasks go to**.",
            "Press **Remove status**.",
          ],
        },
        "All tasks that had it get the other status, those in the trash too. The history of a task still shows the old name.",
        {
          list: [
            "A project always keeps at least one open status and one of the kind Done.",
            "The tasks cannot go to a status of the kind Done while one of them is a milestone that waits for the client's approval.",
          ],
        },
      ],
    },
    {
      id: "working-days",
      title: "Working days",
      who: "Leads",
      body: [
        "Choose which **Calendar** the plan counts with: the usual one of the organization, or another one that was made there. The part is here only if the organization has a calendar. Without one, Monday to Friday are worked.",
        "A project for a client in another country, for example, can follow the holidays there.",
        "A different calendar moves no task. It counts from the next time something is moved in the Gantt. See [Working days, holidays and time off](planning#working-days).",
        "Administrators make the calendars under [Settings](organization-settings).",
      ],
    },
    {
      id: "fields",
      title: "Fields of your own",
      who: "Leads",
      body: [
        "Add a field for something your tasks need and Stratum does not have, such as a room, a supplier or a cost. Every task of the project then has it, empty at first. A project can have up to 30.",
        {
          steps: [
            "Type a name under **New field**.",
            "Choose what it **Holds**. For money, choose the currency. For a choice, write one choice on each line.",
            "Press **Add field**.",
          ],
        },
        {
          table: {
            head: ["Holds", "What people can enter"],
            rows: [
              ["Text", "Words, up to 2,000 characters"],
              ["Number", "A number, with or without decimals"],
              ["Money", "An amount, always in the same currency"],
              ["Date", "A day"],
              ["Person", "Someone who works on the project"],
              ["Choice", "One from a list of up to 100"],
              ["Link", "A web address or an email address"],
            ],
          },
        },
        "Everyone who can open the tasks sees the fields. Whoever may change a task can fill them in.",
        "A field can also be a column in the list, and you can sort by it. Fields that hold a choice or a person can be used to filter and to group. See [Views and filters](views).",
        {
          note: "What a field holds, and its currency, cannot be changed later.",
        },
      ],
    },
    {
      id: "change-field",
      title: "Changing or removing a field",
      who: "Leads",
      body: [
        "**Edit** changes the name of a field. For a choice you can also rename, add and remove the choices there. A renamed choice changes on every task that has it.",
        {
          careful:
            "Removing a choice takes it off every task that has it. Removing a field takes all of its values off all tasks. Neither can be undone.",
        },
        "The history of each task still says what was filled in.",
      ],
    },
    {
      id: "labels",
      title: "Labels",
      who: "Leads and managers",
      body: [
        "Labels are short words to sort tasks by. A task can have several, and you can [filter by them](views#filters). Whoever may change a task can put labels on it, but only from the ones made here.",
        "Type a name under **New label** and press **Add label**. A name can have up to 50 characters, and a project up to 100 labels.",
        {
          terms: [
            ["Rename", "Changes the label on every task that has it."],
            ["Remove", "Takes the label off every task that has it. The tasks stay."],
          ],
        },
        {
          careful:
            "A removed label cannot be brought back. You would have to put it on each task again.",
        },
        {
          note: "If only one value can be right for a task, use a field that holds a choice instead.",
        },
      ],
    },
    {
      id: "export",
      title: "Exporting a project",
      who: "Leads",
      body: [
        "**Export project** downloads one ZIP file with three files in it.",
        {
          list: [
            "The whole project, for other programs: its details, members, status updates and tasks, as JSON.",
            "The tasks as a CSV file, which a spreadsheet can open.",
            "The history of the tasks, also as CSV.",
          ],
        },
        "Comments, files, time and the budget are not in it, and neither are tasks in the trash. Each export is recorded in the organization's [audit log](audit-log).",
        {
          note: "The file has the names of people and everything written in the tasks. Keep it where only the right people can open it.",
        },
      ],
    },
    {
      id: "archive",
      title: "Archiving a project",
      who: "Leads",
      body: [
        "Archive a project when its work is over. Everyone on it can still read everything, and nobody can change the work.",
        {
          list: [
            "Tasks that repeat make no new ones.",
            "Statuses, working days, fields and labels are no longer shown under **Setup**.",
            "You can still add and remove members, so others can look things up.",
          ],
        },
        "**Take out of the archive** makes it an ordinary project again, with everything as it was.",
      ],
    },
    {
      id: "delete",
      title: "Deleting a project",
      who: "Leads",
      body: [
        "Delete a project only if it should not exist, such as one made by mistake. For work that is over, archive it.",
        "**Delete project** asks first. After that nobody can open it. For 30 days, its leads and the administrators and owners of the organization can restore it from the **All projects** page.",
        {
          careful: "After 30 days the project is removed for good, with all its tasks.",
        },
      ],
    },
  ],
};
