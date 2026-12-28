import type { DocPage } from "../words.ts";

export const planning: DocPage = {
  slug: "planning",
  title: "Planning in time",
  glyph: "gantt",
  about:
    "Give tasks dates, say what waits for what, and see before you save what a change does to the rest of the plan.",
  sections: [
    {
      id: "start",
      title: "From tasks to a plan",
      who: "Leads and managers. Everyone else on the project can read the plan",
      body: [
        {
          steps: [
            "Add the tasks, and split the large ones into subtasks.",
            "Give each a start and a due date, in the task or in the **Gantt**.",
            "Say what waits for what.",
            "Add milestones for the dates that matter.",
            "Look at when the project ends, and at the critical tasks.",
            "Start the project. This also saves the baseline, so you can see later how far the plan moved.",
          ],
        },
        "Not every task needs dates. Tasks without them are left out of all that is worked out here.",
      ],
    },
    {
      id: "gantt",
      title: "Reading the Gantt",
      body: [
        "On the **Tasks** tab, choose **Gantt**. Each task is a line, and its bar runs from its start to its due date.",
        {
          table: {
            head: ["What you see", "What it means"],
            rows: [
              ["A bar", "A task, in the colour of its status"],
              ["A bracket", "A task with subtasks, around all of them"],
              ["A diamond", "A milestone"],
              ["A line between two bars", "One waits for the other"],
              ["A thick dark edge", "A critical task"],
              ["A thin line under a bar", "Where the baseline has it"],
              ["A shaded stretch", "Days that are not worked"],
              ["The red line", "Today"],
            ],
          },
        },
        "**Show** sets how much time fits on the screen, from 6 weeks to 2 years. **Earlier** and **Later** move along in time, **Today** brings you back. If a bar is outside what you see, its dates stand at the side.",
        "Filters, groups and order work here as they do in the list. See [Views and filters](views#filters).",
        "Rest the pointer on a bar to read its dates, and how many working days it can slip before the project ends later.",
      ],
    },
    {
      id: "try",
      title: "Moving tasks, and trying it first",
      who: "Leads and managers",
      body: [
        "In the Gantt nothing is saved until you say so. You first see everything that would move.",
        {
          steps: [
            "Drag a bar to move the task. It keeps its number of working days. Drag one of its ends to make it longer or shorter. Or press the bar, type the dates, and choose **See what else moves**.",
            "A bar with **New dates** appears. It says how many more tasks move, and whether the project ends later or earlier. Open the list below it for the old and new dates.",
            "Move more tasks if you like. All of it is worked out together.",
            "Press **Save new dates**, or **Cancel** to leave everything as it was.",
          ],
        },
        "For a task without dates, press **Set dates** on its line.",
        "After saving, **Undo** puts the old dates back, except where someone changed them since. You have 24 hours for that. See [Undoing a change to many tasks](tasks#undo).",
        "If someone else changes the plan while you are trying, nothing is saved over their work. You are asked to look again first.",
      ],
    },
    {
      id: "what-moves",
      title: "What moves, and what stays",
      body: [
        "When you move a task in the Gantt, these rules decide what happens to the others.",
        {
          list: [
            "Tasks that wait for it are pushed later, as far as needed and no further.",
            "Nothing is ever pulled earlier by itself. If you finish sooner, the tasks after it keep their dates until you move them.",
            "A pushed task takes as many working days as before.",
            "Days off are skipped, and so is the time off of the task's owner.",
            "If you move a task with subtasks, they move with it. If a subtask moves out of it, the task above stretches.",
            "Done tasks stay where they are, and still hold back what waits for them.",
            "Cancelled tasks hold nothing back.",
            "Tasks without dates get none by this.",
          ],
        },
      ],
    },
    {
      id: "dates-in-task",
      title: "Changing a date in the task itself",
      body: [
        "A date you change in the task panel, or for many tasks at once in the list, changes only those tasks. Nothing else moves, even if it waits for them.",
        "The Gantt then notices that the plan no longer fits, and says how many tasks lie earlier than what they wait for allows. Press **Show where they would go** to see the dates that would fit. Save them, or cancel and solve it in another way.",
        {
          note: "So a dependency never changes your dates behind your back. Someone always looks and saves.",
        },
      ],
    },
    {
      id: "dependencies",
      title: "Dependencies",
      who: "Leads and managers",
      body: [
        "A dependency says that one task has to wait for another.",
        {
          steps: [
            "Open the task that has to wait.",
            "Press **Add what it waits for**.",
            "Choose the **Task to wait for**.",
            "Choose **How** the two are tied. Usually the first kind is right.",
            "Give the **Working days between**, if there should be a gap. Less than 0 lets the two overlap.",
            "Press **Add**.",
          ],
        },
        {
          table: {
            head: ["How", "Example"],
            rows: [
              ["This one starts after it finishes", "Painting starts when the plaster is done"],
              ["This one starts after it starts", "Testing starts once building has begun"],
              ["This one finishes after it finishes", "The manual is finished after the product"],
              ["This one finishes after it starts", "The old system stops once the new one runs"],
            ],
          },
        },
        "The task then lists it under **Waits for**. The other task lists yours under **Holds back**. Adding or removing a dependency moves no dates.",
        {
          list: [
            "Both tasks have to be in the same project.",
            "Tasks cannot wait for each other in a circle.",
            "A task cannot wait for a task it is part of, or for its own subtask.",
            "A task can wait for up to 100 others.",
          ],
        },
        "To change the kind or the days between, remove the dependency and add it again.",
      ],
    },
    {
      id: "milestones",
      title: "Milestones",
      who: "Leads and managers",
      body: [
        "A milestone is a date to reach, such as a delivery or a decision. It has one date and takes no time itself.",
        "Open a task and tick **Milestone**. Its start date is taken away and the due date becomes its **Date**. A task that has subtasks cannot become a milestone.",
        "A milestone counts as the end of its day. Work that waits for it starts on the next working day.",
        "In a project with a client, you can ask the client to approve a milestone. See [Clients](clients).",
      ],
    },
    {
      id: "critical",
      title: "Critical tasks, and when the project ends",
      body: [
        "A line above the Gantt says when the project ends, how that compares with the baseline, and how many tasks are critical.",
        "A task is critical when it cannot slip by a single working day without the whole project ending later. Together, these tasks are the critical path: watch them first.",
        "Other tasks have room. Rest the pointer on a bar to see how many working days it can slip.",
        "Only open tasks with dates are counted. The end is the last date among these tasks, and not the due date on the project's **Overview**.",
      ],
    },
    {
      id: "baseline",
      title: "The baseline",
      who: "Leads and managers save it",
      body: [
        "The baseline is the plan as it was agreed. It keeps the start, the due date and the estimate of every task that is not cancelled, so you can compare the plan of today with it.",
        {
          list: [
            "It is saved by itself when the project starts. That is when a lead presses **Start project** in the Gantt, or sets the project's status to Active.",
            "If a project has none yet, a lead or manager can press **Save baseline** in the Gantt. At least one open task needs a date.",
          ],
        },
        "From then on the line above the Gantt says **as planned**, or by how many days the end moved. Each bar has a thin line under it where it was planned, and the task panel says how far the task moved.",
        {
          careful:
            "A project has one baseline. It cannot be replaced or removed, so check the dates before you save it.",
        },
      ],
    },
    {
      id: "working-days",
      title: "Working days, holidays and time off",
      body: [
        "Lengths and gaps are counted in working days. Which days those are comes from a calendar:",
        {
          list: [
            "The calendar a lead chose for the project, under [Working days](project-setup#working-days).",
            "Otherwise the usual calendar of the organization.",
            "Otherwise Monday to Friday, without holidays.",
          ],
        },
        "Administrators keep the calendars and their holidays under [Settings](organization-settings).",
        "People enter their own time off on [their account page](your-account). When the plan moves a task, it skips the time off of its owner.",
        {
          note: "A changed calendar or new time off moves no task by itself. The next time you move something in the Gantt, it is taken into account.",
        },
      ],
    },
  ],
};
