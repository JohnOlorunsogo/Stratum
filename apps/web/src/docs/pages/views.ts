import type { DocPage } from "../words.ts";

export const views: DocPage = {
  slug: "views",
  title: "Views and filters",
  glyph: "filter",
  about:
    "Four ways to look at the tasks of a project, how to show only what you need, and how to keep that as a view.",
  sections: [
    {
      id: "ways",
      title: "Four ways to show tasks",
      body: [
        "On the **Tasks** tab of a project, choose how to see the work. All four show the same tasks, so a change in one shows in the others.",
        {
          table: {
            head: ["Way", "Good for"],
            rows: [
              ["List", "Reading many tasks, sorting them, and changing many at once"],
              ["Board", "Seeing how far the work is, and moving it on"],
              ["Gantt", "Planning in time. See [Planning in time](planning)"],
              ["Calendar", "Seeing what is due in a month"],
            ],
          },
        },
        "The filter stays on when you go from one to another.",
      ],
    },
    {
      id: "list",
      title: "The list",
      body: [
        "One line for each task. Click a line to open the task at the side. Subtasks stand under the task they are part of, as long as the list is in the order of the plan.",
        {
          list: [
            "Click the heading of a column to sort by it. Click it again to turn the order round. The columns for people cannot be sorted.",
            "Tick tasks to [change many at once](tasks#many).",
            "When someone else changes a task while you look, their name appears beside it for a moment.",
          ],
        },
        "In a narrow window there is not room for every column. A line under the list says which ones are left out. A wider window shows them again.",
      ],
    },
    {
      id: "board",
      title: "The board",
      body: [
        "One column for each status, in the order set under [Statuses](project-setup#statuses). A card shows the number and title, a high or critical priority, its labels, its owner, how many subtasks are done, and when it is due.",
        "Drag a card to another column to change its status, or up and down to change its place. Anyone who may change the task can do this.",
        {
          note: "The place of a card is its place in the plan. It is the same for everyone, and the list follows it too. Groups and sorting do not change the board.",
        },
        "Without a mouse:",
        {
          steps: [
            "Go to a card with `Tab` and the arrow keys, then press the right arrow to reach its grip.",
            "Press `Enter` to pick the card up.",
            "Press `Tab` until you are at the place you want.",
            "Press `Enter` to put it down, or `Escape` to leave it where it was.",
          ],
        },
        "If someone else moved the same card first, the board tells you where they put it. **Use mine** moves it to your column after all. **Keep theirs** leaves it.",
      ],
    },
    {
      id: "calendar",
      title: "The calendar",
      body: [
        "One month at a time, with each task on the day it is due. **Earlier** and **Later** go a month back and forth, **Today** returns to this month.",
        {
          list: [
            "Milestones have a diamond in front.",
            "Days off are shaded, and holidays show their name.",
            "A day shows four tasks. Press the line below them to see the rest.",
            "Tasks without a due date cannot be shown. A line under the calendar says how many there are.",
          ],
        },
        "The calendar is for reading. To change a date, open the task, or drag its bar in the [Gantt](planning#gantt).",
      ],
    },
    {
      id: "find",
      title: "Finding one task",
      body: [
        "Type in the **Find** box above the tasks. It looks for a part of the title, or for the number, with or without the code of the project: both `WEB-12` and `12` work.",
        "To look through all your projects at once, use [Search](finding-your-way#search) in the menu.",
      ],
    },
    {
      id: "filters",
      title: "Filters",
      body: [
        "Press **Filter and sort** and choose what the tasks must have. The number on the button says how many fields are in use.",
        {
          terms: [
            ["Status", "One or more statuses of this project."],
            [
              "Owner",
              "One or more people, **No owner**, or **Whoever is looking**, which finds the tasks of the person who opens the view.",
            ],
            [
              "Due",
              "**Overdue**, **Today**, **This week** or **No date**. This week runs from today to Sunday. Overdue leaves out what is done or cancelled.",
            ],
            ["Priority", "One or more priorities."],
            ["Labels", "One or more labels, if the project has any."],
            [
              "Fields of your own",
              "Those that hold a choice or a person. See [Fields](project-setup#fields).",
            ],
          ],
        },
        "Several choices in one field widen the result: Ready and In progress shows both. A second field narrows it: of those, only the ones with a high priority.",
        "Above the tasks you see how many match, out of how many. **Clear the filter** shows all tasks again and leaves the order, the groups and the columns as they are.",
        {
          note: "A filter changes only what you see. Nobody else notices it, and it changes no task.",
        },
      ],
    },
    {
      id: "order",
      title: "Order and groups",
      body: [
        "Under **Filter and sort** you also choose how the tasks are arranged.",
        {
          terms: [
            [
              "In order of",
              "**The plan** is the order of the cards on the board, with subtasks under their task. You can also sort by number, title, status, priority, dates, estimate, or a field of your own.",
            ],
            [
              "Direction",
              "**Lowest first** or **Highest first**. Tasks where the field is empty come last either way.",
            ],
            [
              "In groups by",
              "Status, owner, priority, or a field of your own that holds a choice or a person. This works in the list and in the Gantt.",
            ],
          ],
        },
        "Sorted by anything other than the plan, subtasks stand in the list like all other tasks, and no longer under the task they are part of.",
      ],
    },
    {
      id: "columns",
      title: "Columns",
      body: [
        "Under **Filter and sort**, choose which **Columns** the list has. The title is always there. At first you see the number, the status, the owner and the due date.",
        "You can add contributors, priority, start, estimate, and the project's own fields.",
      ],
    },
    {
      id: "share",
      title: "Sending what you see",
      body: [
        "The filter, the order, the groups and the columns are part of the address of the page. They are still there after you reload it.",
        "Copy the address and send it to a colleague, and they see the tasks in the same way. They must be able to open the project.",
      ],
    },
    {
      id: "saved",
      title: "Saved views",
      body: [
        "Keep a filter you use often as a view. It remembers the filter, the order, the groups, the columns, and whether you were looking at the list, the board, the Gantt or the calendar.",
        {
          steps: [
            "Set up the tasks the way you want to see them.",
            "Press **Save as a view** and give it a name.",
            "Leads and managers can tick **Everyone on the project sees it**.",
            "Save it. From now on it is in the **View** list.",
          ],
        },
        "**All tasks** at the top of that list brings you back to the project without a filter.",
        {
          terms: [
            [
              "Save changes",
              "Appears after you change something in a view you may change. It keeps what you see now in that view.",
            ],
            ["Rename view", "Changes its name and, for leads and managers, who sees it."],
            ["Delete view", "Removes the view. The tasks stay."],
          ],
        },
        "Each view needs a name of its own, of up to 60 characters.",
        {
          careful:
            "A deleted view does not go to the trash. If it was shared, it is gone for everyone on the project.",
        },
      ],
    },
    {
      id: "who-sees",
      title: "Who sees a saved view",
      body: [
        {
          table: {
            head: ["View", "Who sees it", "Who may change or delete it"],
            rows: [
              ["Your own", "Only you. The list says **only you** beside it", "You"],
              ["Shared", "Everyone who can open the project's tasks", "Leads and managers"],
            ],
          },
        },
        "Anyone who can open the tasks may keep views of their own, viewers too. A project holds up to 50 shared views, and up to 50 of your own.",
        "When a lead or manager stops sharing a view, it becomes their own, and the others no longer see it.",
        {
          note: "A view shows tasks, it does not give access to them. Nobody sees more through a view than they could without it.",
        },
      ],
    },
    {
      id: "changed-setup",
      title: "When a status, label or field is removed",
      body: [
        "Views that used it keep working. In the filter it is then shown as removed, until you take it out and save the view. A view that was sorted by a removed field goes back to the order of the plan.",
        "In an archived project you can still use every view, but not save or change one.",
      ],
    },
  ],
};
