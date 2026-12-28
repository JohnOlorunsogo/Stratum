import type { DocPage } from "../words.ts";

export const templates: DocPage = {
  slug: "templates",
  title: "Templates",
  glyph: "templates",
  about: "Begin with a plan that has worked before, one of ours or one of your own.",
  sections: [
    {
      id: "what",
      title: "What a template is",
      body: [
        "A template is a plan without names and dates. It holds the tasks with their descriptions, estimates and order, how many working days lie between them, and which role does what. When you start a project from it, you say who takes each role and when it begins, and the plan is there.",
        "**Templates** in the menu has two kinds. **From Stratum** are ready-made plans for many fields of work. **Your own** are those that your organization saved.",
        "Everyone in the organization except guests can read all of them.",
      ],
    },
    {
      id: "from-stratum",
      title: "Find a plan from Stratum",
      body: [
        {
          list: [
            "Choose a field of work to see its plans. **All fields of work** leads back.",
            "Or type under **Find a template**. The search also knows other words for the same thing, so a wedding is found by the bride.",
            "**Look inside** shows every phase and every task, with the role that does it and how long it takes.",
          ],
        },
        "Plans from Stratum cannot be changed. Start a project from one, change that, and save it as a template of your own.",
      ],
    },
    {
      id: "start",
      title: "Start a project from a template",
      who: "Everyone who may start projects",
      body: [
        {
          steps: [
            "Press **Start a project** beside the template. The form opens with it already chosen.",
            "Give the project a name, and set the **Start**. All dates are counted from it in working days. Leave it empty to have the tasks without dates.",
            "Under **Who does what**, choose a person for each role, or leave **Nobody yet**.",
            "Press **Create project**.",
          ],
        },
        "The people you choose join the project as contributors and are told about their tasks. Their days off are respected when the dates are set. If you gave a start, the project opens on its Gantt chart.",
        {
          note: "A project does not follow its template. If the template changes later, projects made from it stay as they are.",
        },
        "The whole form is explained under [Start a project](projects#create).",
      ],
    },
    {
      id: "save",
      title: "Save a project as a template",
      who: "Leads of the project",
      body: [
        {
          steps: [
            "Open the **Overview** tab of the project and go to **Do it again**.",
            "Press **Save as template**.",
            "Give it a **Template name**, and say in **What it is for** when to use it. These words also find it later.",
            "Under **Roles instead of names**, write a role for each person, such as Designer or Developer. Two with the same name become one role.",
            "Press **Save template**.",
          ],
        },
        "This also works with an archived project, so a finished one can become the next plan.",
        {
          careful:
            "Everyone in the organization except guests can read the template, even if the project is private. Look through the titles and descriptions first.",
        },
      ],
    },
    {
      id: "holds",
      title: "What is kept and what is not",
      body: [
        {
          table: {
            head: ["Kept", "Left out"],
            rows: [
              [
                "Tasks, subtasks and milestones, with their descriptions",
                "Cancelled tasks and what is in the trash",
              ],
              ["Priorities, estimates and labels", "Comments, files and hours"],
              [
                "Dependencies, and the spacing in working days",
                "Dates. They follow from the start",
              ],
              ["Statuses and custom fields", "Fields that name a person"],
              ["The role of the owner of each task", "Names, and people who only help"],
            ],
          },
        },
        "Tasks that were already begun or done go back to the beginning.",
      ],
    },
    {
      id: "versions",
      title: "Improve a template",
      who: "The person who saved it, and administrators",
      body: [
        {
          steps: [
            "Start a project from the template.",
            "Change its tasks until the plan is as you want it.",
            "Press **Save as template** on its **Overview** tab.",
            "Under **Save it as**, choose the next version, and press **Save template**.",
          ],
        },
        "From then on, new projects begin with the newest version. **Versions** lists them all, with what each holds, who saved it and when. You can start a project from an older one there.",
        "The **Overview** of a project says which template and version it was made from, and which is the newest.",
      ],
    },
    {
      id: "manage",
      title: "Rename or remove a template",
      who: "The person who saved it, and administrators",
      body: [
        "**Rename** changes its name and what it is for. Its tasks change only with a new version.",
        "**Remove** takes it away for everyone. Projects made from it stay.",
        { careful: "A removed template cannot be brought back, and all its versions go with it." },
      ],
    },
    {
      id: "limits",
      title: "Limits",
      body: [
        {
          list: [
            "An organization can have 200 templates of its own, each with a different name.",
            "A template can have 100 versions, 2,000 tasks and 50 roles.",
          ],
        },
      ],
    },
  ],
};
