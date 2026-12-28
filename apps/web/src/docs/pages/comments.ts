import type { DocPage } from "../words.ts";

export const comments: DocPage = {
  slug: "comments",
  title: "Comments and activity",
  glyph: "comment",
  about: "Talk where the work is, choose whether the client reads along, and see what happened.",
  sections: [
    {
      id: "where",
      title: "Where to talk",
      body: [
        {
          terms: [
            ["On a task", "In the panel of the task. For everything about this one piece of work."],
            ["On a file", "On the page of the file, under **Comments**."],
            [
              "On the project",
              "On the **Activity** tab, under **Discussion**. For what concerns the project as a whole.",
            ],
          ],
        },
        "Leads, managers and contributors of a project can write. Viewers, and members who can read a project without being on it, can only read. In an archived project nobody can write.",
      ],
    },
    {
      id: "write",
      title: "Write a comment",
      who: "Leads, managers and contributors",
      body: [
        {
          steps: [
            "Press **Write a comment**.",
            "Type your text. The buttons above it make words bold or italic, and add headings, lists, quotes, code and links.",
            "If the project has a client, choose **Who sees it**.",
            "Press **Comment to the team** or **Comment to the client**. The button always says who will read it.",
          ],
        },
        "If you go to another page before sending, your draft waits for you. It is kept until you close or reload the browser tab. **Discard** throws it away.",
      ],
    },
    {
      id: "reply",
      title: "Reply",
      body: [
        "**Reply** under a comment keeps question and answer together. A reply is seen by the same people as the comment it belongs to. There is one level: replies stand in the order they were written, and have no replies of their own.",
      ],
    },
    {
      id: "mentions",
      title: "Name someone",
      body: [
        "Type `@` and part of a name, then choose a person or a team. They are told that you mentioned them. Naming a team tells everyone in it.",
        {
          list: [
            "Naming somebody does not let them into a project. If someone cannot open it, they are not told, and you are shown who that is.",
            "A lead can then press **Add to project**. They join as a viewer. **Leave it** leaves things as they are.",
            "When you edit a comment, only people you name for the first time are told.",
            "One comment can name up to 50 people and teams.",
          ],
        },
      ],
    },
    {
      id: "client",
      title: "What clients see",
      body: [
        "On a project with a client, every comment carries **Team only** or **Client sees this**. A new comment is for your team unless you choose **Your team and the client**.",
        {
          list: [
            "Clients read only comments that were written for them: on the project, on tasks shared with them, and on files shared with them.",
            "Everything a client writes can be read by your team and by the other clients on the project.",
            "Clients can edit and delete their own comments. They cannot name people.",
            "Leads and managers are told when a client writes.",
          ],
        },
        {
          careful:
            "Who sees a comment cannot be changed after it is sent. If something went to the client by mistake, delete it at once. They may have read it already.",
        },
        "When a task moves to another project, its comments go along and become **Team only**. More about sharing under [Clients](clients) and [The client portal](client-portal).",
      ],
    },
    {
      id: "edit",
      title: "Edit a comment",
      who: "The person who wrote it",
      body: [
        "Press **Edit**, change the text and press **Save comment**. The comment is then marked **Edited**. Pressing that word shows what it said before each change, up to the last 100.",
      ],
    },
    {
      id: "delete",
      title: "Delete a comment",
      who: "The person who wrote it, and leads and managers",
      body: [
        "**Delete** asks once, then removes the comment. If others have replied, their replies stay, and a line says that there was a comment. When a lead or manager deletes what somebody else wrote, that is noted on the [audit log](audit-log).",
        {
          careful:
            "The words and all earlier versions go for good. Comments are not kept in the trash.",
        },
      ],
    },
    {
      id: "activity",
      title: "What happened in a project",
      body: [
        "**What happened**, on the **Activity** tab, lists the changes in a project with the newest first: who did it, when, and which part changed. It does not repeat the old and new values.",
        {
          list: [
            "**By** shows the changes of one person.",
            "**About** shows one kind: **Tasks**, **Comments**, **Files**, **Approvals**, **Plan** or **Project**.",
            "**Show older** goes further back.",
          ],
        },
        "What nobody did by hand is listed as done by Stratum. The history of a single task is in its own panel. See [Tasks](tasks).",
      ],
    },
    {
      id: "limits",
      title: "Limits",
      body: [
        {
          list: ["A comment holds up to 50,000 letters.", "A comment can have up to 500 replies."],
        },
        "To find a comment again, use **Search** in the menu. It finds the words of every comment you may read.",
      ],
    },
  ],
};
