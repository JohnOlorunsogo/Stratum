import type { DocPage } from "../words.ts";

export const tasks: DocPage = {
  slug: "tasks",
  title: "Tasks",
  glyph: "tasks",
  about:
    "A task is one piece of work in a project. This page covers how to add, fill in, change, repeat, move and delete them.",
  sections: [
    {
      id: "add",
      title: "Adding a task",
      who: "Leads, managers and contributors",
      body: [
        {
          steps: [
            "Open the project. You start on its **Tasks** tab.",
            "Type what has to be done in the **Add a task** box. A title may be up to 500 characters long.",
            "Press `Enter` or **Add task**.",
          ],
        },
        "The new task belongs to you, has the priority Normal and the first open status of the project, and stands at the end of the plan. It gets the next number of the project, such as `WEB-12`. That number stays with it for as long as it is in the project.",
        {
          note: "If a filter is on and the new task does not match it, a line tells you that it was added but is hidden. Clear the filter to see it.",
        },
        "To bring in many tasks at once, [import a spreadsheet](import). To start a project with its tasks already there, use [a template](templates).",
      ],
    },
    {
      id: "panel",
      title: "The task panel",
      body: [
        "Click a task in the list, on the board, or in the calendar, and it opens at the side. **Close** or `Escape` closes it. The address in your browser then leads to this task, so you can send it to a colleague who may open the project.",
        {
          terms: [
            ["Details", "Everything about the task: who, when, how much, and its description."],
            [
              "Time",
              "Time worked on it, against the estimate. Leads and managers see everyone's, others see their own. See [Time](time).",
            ],
            ["Files", "The files of this task. See [Files](files)."],
            ["Comments", "The conversation about it. See [Comments](comments)."],
            ["History", "Every change, with who made it and what was there before."],
          ],
        },
        "There is no save button for the fields. A choice is saved when you make it. The title and the boxes you type in are saved when you press `Enter` or leave the box. Only the description has a button of its own.",
      ],
    },
    {
      id: "who-may-change",
      title: "Who may change a task",
      body: [
        "It depends on your role in the project, and on whether the task is yours. See [Roles](roles) for the whole picture.",
        {
          table: {
            head: ["Role in the project", "What they may do with tasks"],
            rows: [
              ["Lead or manager", "Add, change, move and delete every task."],
              [
                "Contributor",
                "Add tasks. Change those they own or help with, except the fields below. Delete those they created.",
              ],
              ["Viewer", "Read everything, change nothing."],
            ],
          },
        },
        "Some fields are for leads and managers only, because they change the plan or what others have to do:",
        {
          list: [
            "The owner and the contributors",
            "The start and due dates, and whether it is a milestone",
            "What it waits for, and whether it repeats",
            "Everything about the client",
          ],
        },
        "If you may only read a task, the panel says so at the top and its fields are closed.",
      ],
    },
    {
      id: "fields",
      title: "The fields of a task",
      body: [
        {
          terms: [
            ["Title", "What has to be done, in one line."],
            ["Status", "How far it is. See [Status and priority](tasks#status)."],
            ["Priority", "Critical, High, Normal or Low."],
            [
              "Owner",
              "The one person who answers for it, or **No owner**. See [Owner and contributors](tasks#people).",
            ],
            ["Contributors", "The people who help."],
            [
              "Milestone",
              "One date to reach, with no work of its own. See [Milestones](planning#milestones).",
            ],
            [
              "Start and Due",
              "The first and the last day of the work. The due date cannot be before the start. A milestone has a single **Date** instead.",
            ],
            [
              "Repeats",
              "Whether a new one is made again and again. See [Repeating](tasks#repeating).",
            ],
            [
              "Waits for and Holds back",
              "The tasks before and after it. See [Dependencies](planning#dependencies).",
            ],
            [
              "Estimate",
              "How much work it is. Type `2h 30m`, `90m`, `1:30` or `1.5`, which means hours. Time worked is compared with it.",
            ],
            [
              "Labels",
              "Words of your project's own, to sort tasks by. A task can have up to 50. Leads and managers [make them in Setup](project-setup#labels).",
            ],
            ["Part of", "The task it is a subtask of. Empty when it stands on its own."],
            ["Created by", "Who added it, and when. This cannot be changed."],
          ],
        },
        "If the project has fields of its own, they are here too. See [Fields](project-setup#fields). If the project has a client, the panel also shows what the client sees of this task and what they are asked to do. See [Clients](clients).",
      ],
    },
    {
      id: "status",
      title: "Status and priority",
      body: [
        "A new project starts with five statuses: Backlog, Ready, In progress, Done and Cancelled. A lead can [change them](project-setup#statuses), so yours may have other names. Each status is of one of five kinds, and it is the kind that counts for everything Stratum works out.",
        {
          table: {
            head: ["Kind", "What it means"],
            rows: [
              ["Backlog", "Not planned yet"],
              ["Ready", "Can be started"],
              ["Active", "Being worked on"],
              ["Done", "Finished"],
              ["Cancelled", "Will not happen"],
            ],
          },
        },
        "A task is open until its status is of the kind Done or Cancelled. An open task whose due date has passed is marked late.",
        "The moment a task gets a status of the kind Done, it is noted as completed. Give it another status and it is open again.",
        {
          note: "A milestone that needs the client's approval cannot be set to Done before the client has approved it.",
        },
      ],
    },
    {
      id: "people",
      title: "Owner and contributors",
      who: "Leads and managers choose them",
      body: [
        "A task has one owner, so it is always clear who answers for it. Contributors help. You can choose anyone who works on the project, directly or through a team. Someone who is missing from the list has to be [added to the project](projects) first.",
        {
          list: [
            "The task appears in **My Work** of its owner and of its contributors.",
            "Both may change it, apart from the fields for leads and managers.",
            "Someone who is given a task is told of it, in the way they chose under [Notifications](notifications).",
            "The owner is never also a contributor. Make a contributor the owner, and they leave the list of contributors.",
          ],
        },
        "A task can have up to 50 contributors.",
      ],
    },
    {
      id: "description",
      title: "The description",
      body: [
        {
          steps: [
            "Press **Add description**, or **Edit description** if there is one.",
            "Write. The buttons above the text make words bold or italic, and add code, headings, lists, quotes and links.",
            "Press **Save description**.",
          ],
        },
        "You can also type the signs yourself:",
        {
          table: {
            head: ["Type", "And get"],
            rows: [
              ["Two stars on both sides of the words", "Bold"],
              ["One star on both sides of the words", "Italic"],
              ["Two `#` and a space at the start of a line", "A heading"],
              ["`-` and a space at the start of a line", "A list with points"],
              ["`1.` and a space at the start of a line", "A numbered list"],
              ["`>` and a space at the start of a line", "A quote"],
            ],
          },
        },
        "Words you have not saved wait for you while you look at other tasks. They are lost when you reload or close the page. **Discard** throws them away.",
      ],
    },
    {
      id: "subtasks",
      title: "Subtasks",
      body: [
        "Split a large task into smaller ones. A subtask is a full task, with its own number, owner, dates and status.",
        {
          steps: ["Open the task.", "Type a title in the **Add a subtask** box and press **Add**."],
        },
        "The task then says how many of its subtasks are done. Cancelled ones are not counted.",
        "To make an existing task a subtask, open it and choose the other task under **Part of**. Empty the field to let it stand on its own again.",
        {
          list: [
            "Tasks go three levels deep: a task, its subtasks, and theirs.",
            "A milestone cannot have subtasks.",
            "A task cannot be part of itself or of one of its own subtasks.",
          ],
        },
        "Finishing all subtasks does not finish the task above them. Set its status yourself.",
      ],
    },
    {
      id: "two-people",
      title: "When two people change the same task",
      body: [
        "Changes of others appear on your screen by themselves. If two of you change different fields, both changes stand.",
        "If you change the same field at the same moment, the second one is asked. The panel says **Someone changed this first.** and shows what they chose.",
        {
          terms: [
            ["Use mine", "Saves your version over theirs."],
            ["Keep theirs", "Drops your change."],
          ],
        },
        "The history keeps every version, whichever you choose.",
      ],
    },
    {
      id: "repeating",
      title: "Repeating a task",
      who: "Leads and managers",
      body: [
        "For work that comes back, such as a weekly report. A task needs a date first, because it repeats from there.",
        {
          steps: [
            "Open the task and press **Repeat this task**.",
            "Say how often under **Every**, from 1 to 99, and choose working days, weeks or months under **Counted in**.",
            "For weeks, choose at least one day of the week.",
            "Give a **Last day, if there is one**. Left empty, it goes on.",
            "Press **Save**.",
          ],
        },
        "The next one is made the day before it begins. It is a copy of the newest one, so a change you make to the newest carries on into the next.",
        {
          table: {
            head: ["Part of the task", "In the next one"],
            rows: [
              ["Title, description, priority, estimate, labels, own fields", "The same"],
              ["Owner and contributors", "The same, as far as they still work on the project"],
              ["Subtasks", "Copied, with the same distance in working days"],
              ["Status", "The first open status of the project"],
              ["Dependencies and what the client sees", "Not copied"],
            ],
          },
        },
        "Counted in months, it keeps the day of the month. The 31st becomes the last day in a shorter month. If the day is not a working day, the next working day in that month is used, or the last one before it.",
        "Nothing is made while the project is on hold, completed or archived. When the project goes on, only the latest one that was missed is made.",
        "**Change how it repeats** changes the rule from here on. **Stop repeating** ends it. The tasks that are already there stay.",
      ],
    },
    {
      id: "many",
      title: "Changing many at once",
      who: "Leads, managers and contributors",
      body: [
        "In the **List**, tick the box in front of each task. The box at the top ticks every task you see. A bar then shows what you can do with them, for up to 200 at once.",
        {
          terms: [
            [
              "Change",
              "Choose one or more fields under **What to change**, and give them a value. Every chosen task gets it. A field you leave empty is cleared.",
            ],
            [
              "Move",
              "Leads and managers only. Takes the tasks to another project in which you are also a lead or manager.",
            ],
            ["Copy", "Makes copies in this project or in another one where you may add tasks."],
            ["Delete", "Puts them in the trash. See [Deleting and restoring](tasks#delete)."],
            ["Clear", "Takes the ticks away. No task changes."],
          ],
        },
        "Labels and contributors can be added to what is there or taken off, so the others stay.",
        "Tasks that you may not change, or that someone else changed in the meantime, stay as they are. You get a list of them with the reason.",
      ],
    },
    {
      id: "move-copy",
      title: "What moving and copying take along",
      body: [
        "Subtasks go along when you move or copy a task, up to 500 tasks together. In the other project they get new numbers.",
        "The two projects may have different statuses. You say what each status becomes. Stratum proposes the one with the same name, or else one of the same kind.",
        "Before you confirm a move, you see what the other project cannot take:",
        {
          list: [
            "People who do not work on that project are taken off the tasks.",
            "Labels and fields are kept only if that project has some with the same name. A field also has to hold the same kind of value.",
            "Dependencies on tasks that stay behind are removed.",
            "Tasks that repeat stop repeating.",
          ],
        },
        "Copies leave the originals untouched. Dependencies among the copied tasks are copied too. A copy does not repeat. If you may not choose owners in the other project, the copies belong to you.",
      ],
    },
    {
      id: "undo",
      title: "Undoing a change to many tasks",
      body: [
        "After you change, move, copy or delete many tasks, a line says what was done, with an **Undo** button beside it.",
        "Later, with nothing ticked, press **Undo a change to many tasks** above the list. It shows your own changes of the last 24 hours, together with new dates you saved from [the plan](planning#try).",
        {
          list: [
            "You can undo only what you did yourself, and each change once.",
            "What someone changed since then stays as it is.",
          ],
        },
        "A change to a single task has no undo button. Open its **History** to see what was there before, and set it back by hand.",
        {
          careful: "After 24 hours a change to many tasks cannot be undone any more.",
        },
      ],
    },
    {
      id: "history",
      title: "The history of a task",
      body: [
        "The **History** tab lists every change with the newest first: who, when, the field, and what was there before and after. For the description, you can read both versions.",
        "It uses the names that people, labels and statuses had at that moment, even if they were renamed or removed since. Nobody can change or remove a line, whatever their role.",
        "Everything that happened in the whole project is on its **Activity** tab.",
      ],
    },
    {
      id: "delete",
      title: "Deleting and restoring",
      body: [
        "Open the task and press **Delete task**. It goes to the project's **Trash** tab together with its subtasks, and stays there for 30 days.",
        {
          list: [
            "Leads and managers can delete any task, and see everything in the trash.",
            "Contributors can delete a task they created, if they also created all of its subtasks. In the trash they see what they deleted themselves.",
          ],
        },
        "**Restore** puts a task back where it was, with its subtasks. If the task it was part of is gone, it stands on its own.",
        {
          careful:
            "After 30 days a deleted task is removed for good, with its subtasks and its history.",
        },
        {
          note: "If work was planned but will not be done, set its status to Cancelled instead. It then stays findable, with its history.",
        },
      ],
    },
  ],
};
