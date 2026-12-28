import type { DocPage } from "../words.ts";

export const importing: DocPage = {
  slug: "import",
  title: "Importing tasks",
  glyph: "upload",
  about:
    "Bring tasks in from a spreadsheet or another tool, and see the result before it is saved.",
  sections: [
    {
      id: "steps",
      title: "Import a file",
      who: "Leads, managers and contributors of the project, and everyone who may start projects",
      body: [
        {
          steps: [
            "Save your table as CSV. Every spreadsheet can do this, and most tools export it. The first row has to name the columns.",
            "Open **All projects** and choose **Import tasks from a spreadsheet**.",
            "Press **Choose a CSV file**.",
            "Choose the **Project** they go to, unless a column of the file names it.",
            "Look through **Columns**, and change what was not recognised.",
            "Put right what is listed under **To put right**, if anything is.",
            "Check the first tasks under **What you get**, then press the import button at the foot. It says how many tasks there are.",
          ],
        },
        "Nothing is saved until you press that button. Then either all tasks are saved or none.",
      ],
    },
    {
      id: "file",
      title: "The file",
      body: [
        {
          list: [
            "CSV or text, with commas, semicolons or tabs between the columns. Stratum finds out which.",
            "Up to 5 MB, 5,000 tasks and 100 columns.",
            "Tasks for up to 50 projects at once.",
            "Accents and other alphabets are read correctly from the usual ways of saving a file.",
            "Empty rows are skipped.",
          ],
        },
        "An Excel file has to be saved as CSV first. A small example:",
        {
          code: "Title,Status,Owner,Due,Estimate,Part of\nSitemap,Done,ada@example.com,2027-03-05,4,\nHeader,To do,ben@example.com,2027-03-12,2h 30m,Sitemap",
        },
      ],
    },
    {
      id: "columns",
      title: "What a column can become",
      body: [
        "Columns with usual names are recognised, such as Task, Assignee, Deadline or Tags. For every other one, choose what it is, or **Leave out**. Under each column are examples from your file.",
        {
          table: {
            head: ["Column", "What it may hold"],
            rows: [
              ["Title", "Needed for every task. Up to 500 letters"],
              ["Project", "A code or a name. See [projects in the file](import#projects)"],
              ["Description", "Text"],
              ["Status", "A status of the project, or a usual word for one"],
              ["Priority", "Critical, High, Normal or Low, or words such as Urgent, Major or P1"],
              ["Owner, by email", "One email address"],
              ["Contributors, by email", "Up to 50 addresses"],
              ["Labels", "Up to 50 for one task"],
              ["Start", "A date"],
              ["Due", "A date, not before the start"],
              ["Estimate, in hours", "`1.5`, `2h 30m`, `90m` or `1:30`"],
              ["Its number in the file", "What other rows call this task by"],
              ["The task it is part of", "The number or title of another task in the file"],
            ],
          },
        },
        "Separate several people or labels in one cell by a comma, a semicolon or an upright line.",
        "A column can also become a custom field, shown as **Field** with its name. A project you already have needs to have that field. In a new project it is made for you, as a text field.",
      ],
    },
    {
      id: "projects",
      title: "Projects in the file",
      body: [
        "If one column is the project, each task goes to the project with that code or name. Tasks that name none go to the one you choose under **Project for tasks that name none**.",
        "If there is no project with that name, a new one is made, if you may start projects. It is private, you are its lead, and it has the usual statuses.",
      ],
    },
    {
      id: "matching",
      title: "Statuses and dates",
      body: [
        "Usual words for a status are understood, such as doing, closed or to do. For words that Stratum does not know, choose a status under **Words and dates**. The number beside each word is how many tasks have it. A task without a status gets the first open one of the project, and one without a priority gets Normal.",
        "Dates can be written as `2026-05-04`, `04/05/2026` or `4 May 2026`. With the second way, the day or the month can come first. Stratum decides by the other dates in the file, and you can change it under **Dates like 04/05/2026**.",
      ],
    },
    {
      id: "subtasks",
      title: "Subtasks",
      body: [
        "To make a task part of another, name that other task in the column you set to **The task it is part of**. Use its number, if the file has a column for that, or its title. Both tasks have to be in the same file and the same project. Tasks can be three levels deep.",
      ],
    },
    {
      id: "people",
      title: "People",
      body: [
        "People are found by their email address and have to be on the project already. An import never lets anybody into a project. In a project that the import makes, you are the only one so far.",
        "If the file names others, add them to the project first, then choose the file again. Or tick the box that imports the tasks without them, and give the tasks out later.",
        "Contributors of a project can import tasks only for themselves or for nobody.",
        "Whoever is given tasks by an import is told.",
      ],
    },
    {
      id: "labels",
      title: "Labels",
      body: [
        "Leads and managers can bring in new labels. They are listed under **What you get** before they are made. For contributors, the labels have to be there already. A project can have up to 100 labels of up to 50 letters.",
      ],
    },
    {
      id: "wrong-rows",
      title: "Rows with something wrong",
      body: [
        "**To put right** says for each problem which row and column it is in, and what to change. The first 200 are listed. As long as one is left, nothing can be imported. No row is skipped without telling you.",
        {
          steps: [
            "See if another choice under **Columns** or **Words and dates** solves it.",
            "If not, correct the file and choose it again with **Choose another file**.",
          ],
        },
        "If something in the project changes between looking and importing, nothing is saved, and you are asked to look again.",
      ],
    },
    {
      id: "undo",
      title: "If it was the wrong file",
      body: [
        {
          careful:
            "An import cannot be undone in one step. Look at **What you get** before you press the button.",
        },
        "What you can do:",
        {
          list: [
            "If the import made a new project, delete that project in its **Setup**.",
            "Otherwise select the tasks in the list and delete them, up to 200 at a time. See [Tasks](tasks).",
          ],
        },
        "Importing the same file twice makes the tasks twice.",
      ],
    },
  ],
};
