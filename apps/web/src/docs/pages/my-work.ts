import type { DocPage } from "../words.ts";

export const myWork: DocPage = {
  slug: "my-work",
  title: "My Work",
  glyph: "my-work",
  about: "Everything you have to do, from all your projects, in the order it is due.",
  sections: [
    {
      id: "what-it-shows",
      title: "What it shows",
      body: [
        "**My Work** is the first screen of an organization. It lists every open task that you own or help with, whichever project it is in.",
        {
          list: [
            "A task where you help, and somebody else is the owner, carries the tag **Helping**.",
            "**Critical** and **High** stand beside tasks with that priority.",
            "Tasks that are done or cancelled are left out, and so are the tasks of archived projects.",
          ],
        },
        "Press a task to open it in its project. There you can change it, comment on it or log time. See [Tasks](tasks).",
        "The list changes by itself when somebody gives you a task, moves a date or finishes something.",
      ],
    },
    {
      id: "figures",
      title: "The figures at the top",
      body: [
        {
          terms: [
            ["Overdue", "Your open tasks that were due before today."],
            [
              "Due this week",
              "Your open tasks that are due from today until Sunday. What is overdue is counted apart.",
            ],
            ["Worked this week", "The hours you have written down since Monday."],
          ],
        },
      ],
    },
    {
      id: "groups",
      title: "How tasks are sorted",
      body: [
        "Tasks stand in five groups: **Overdue**, **Today**, **This week**, **Later** and **No date**. A group without tasks is not shown.",
        "Inside a group, what you can begin comes first. Tasks that wait for another task come after, and say which one they wait for. The rest of the order is by due date, then by priority.",
        "Each group begins with its first 50 tasks. The button under them shows the rest.",
        {
          note: "Today is the date on your own device. A colleague in another time zone can see a task move to **Overdue** some hours before or after you do.",
        },
      ],
    },
    {
      id: "needs-an-owner",
      title: "Tasks that need an owner",
      who: "Leads and managers of a project",
      body: [
        "**Needs an owner** lists open tasks that nobody has, in the projects you lead or manage. Open one and choose its **Owner**, and it leaves the list. **Show more** brings the next ones.",
      ],
    },
    {
      id: "side",
      title: "Hours and recent activity",
      body: [
        "**Hours this week** shows how your hours are spread over the days. **Go to my time** opens [your time](time), where you add or change hours and submit the week.",
        "**Recent activity** shows the ten newest changes in the projects you are on. For everything that happened in one project, open its **Activity** tab. See [Comments and activity](comments#activity).",
      ],
    },
    {
      id: "empty",
      title: "When it is empty",
      body: [
        "**Nothing to do** means that you own no open task and help with none. To find work, open a project from the menu, or look at **Needs an owner** if you lead one.",
        "If you belong to no project yet, a lead has to add you to one. See [members of a project](projects#members).",
      ],
    },
  ],
};
