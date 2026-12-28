import type { DocPage } from "../words.ts";

export const clients: DocPage = {
  slug: "clients",
  title: "Working with clients",
  glyph: "clients",
  about:
    "Client records, inviting people of a client, sharing work with them and asking for approval.",
  sections: [
    {
      id: "overview",
      title: "How it fits together",
      body: [
        "A client in Stratum is two things that are easy to mix up.",
        {
          terms: [
            [
              "The client record",
              "A name, a currency and contacts, kept under **Clients**. It is for your organization only, and gives nobody access.",
            ],
            [
              "Clients on a project",
              "Real people with an account of their own, whom you invited to one project. They see only what you share there.",
            ],
          ],
        },
        "So the way is this: add the client, choose it on the project, invite the people, share something with them, and ask for their approval.",
        {
          note: "People of a client are free, and do not count as people on your plan. There can be 10 of them for each person who works in your organization, on every plan. See [Your plan](plan).",
        },
      ],
    },
    {
      id: "add",
      title: "Adding a client",
      who: "Everyone who works in the organization",
      body: [
        {
          steps: [
            "Open **Clients** and press **New client**.",
            "Write the **Name**. Each client needs a name of its own.",
            "Choose the **Currency** they pay in. Budgets and rates of their projects begin with it.",
            "Press **Add a contact** for each person you deal with, and fill in what you know.",
            "Press **Add client**.",
          ],
        },
        "Adding a contact sends nothing to them. A contact with an email address is suggested when you invite people to a project of this client. A client can have up to 50 contacts.",
      ],
    },
    {
      id: "change",
      title: "Changing or removing a client",
      body: [
        "Owners and administrators can press **Change client** on the page of the client. Leads of its projects can too.",
        "A new currency holds for projects that have neither a budget nor recorded money. The others keep the one they have. Rates have to be entered again in the new currency.",
        "Only owners and administrators can press **Remove client**, and only when no project is for this client any more. Projects in the [trash](projects) count as well.",
        { careful: "A client that was removed is gone for good, with its contacts." },
        "Owners and administrators also find the [rates](rates) of the client on its page.",
      ],
    },
    {
      id: "project",
      title: "Making a project for a client",
      body: [
        "Choose the **Client** when you make the project, or later on its **Overview** page. The project then has a page called **Client**, where you see everything that concerns them.",
        "Choosing the client shows them nothing. They see the project once a lead has invited them.",
      ],
    },
    {
      id: "invite",
      title: "Inviting people of the client",
      who: "Leads of the project",
      body: [
        {
          steps: [
            "Open the project and go to **Client**.",
            "Under **Clients on this project**, press **Invite** beside a contact, or write an address in **Email of a client** and press **Invite**.",
            "They get an email with a link, and set up an account of their own. What they see then is described in [For clients: your portal](client-portal).",
          ],
        },
        {
          list: [
            "The invitation works for 7 days, and only for that address. **Send again** starts the 7 days anew.",
            "**Withdraw** ends an invitation that was not used yet.",
            "Someone who is already a client on another project of your organization is on this one at once, and gets an email about it.",
            "You cannot invite someone here who works in your organization, or whose address is at a domain that your organization has verified. Add colleagues under **Members**.",
            "An invitation also ends when the person who sent it no longer leads the project.",
          ],
        },
        "**Remove** takes a person off this project. They cannot open it any more. What they decided and wrote stays.",
      ],
    },
    {
      id: "what-they-see",
      title: "What a client sees",
      body: [
        "Nothing is shared by itself. For everything you share, all clients on the project see the same.",
        {
          table: {
            head: ["Part of the project", "What the client sees"],
            rows: [
              [
                "A shared task",
                "Its name, its dates, whether it is a milestone, your note to them, and one of three stages: **Planned**, **Under way** or **Done**",
              ],
              ["A shared file", "The newest version that you shared, with a preview"],
              ["Comments", "Only those marked **Client sees this**"],
              ["Approvals", "What they were asked, and what was answered"],
              [
                "Everything else",
                "Nothing. Not the description, the owner, the status name or your own comments, and never time, rates, budget or receipts",
              ],
            ],
          },
        },
        "To check, press **See the project as the client does** on the **Client** page. You see their page as it is now. Only they can answer and write there.",
      ],
    },
    {
      id: "share-tasks",
      title: "Sharing tasks and milestones",
      who: "Leads and managers of the project",
      body: [
        {
          steps: [
            "Open the task and find the part called **Client**. It is there only if the project has a client.",
            "Tick **The client sees this task**.",
            "Write a **Note to the client** if the name does not say enough. It is saved when you leave the box, and every client on the project can read it.",
            "Tick **It is the client’s turn** if you need something from them. They are notified, and find the task under **Waiting for you**.",
          ],
        },
        "The client's turn ends when you untick it, or when the task is done. A cancelled task is not shown to them.",
        "Untick **The client sees this task** to hide it again. That also takes back a question that is still open. A task you move to another project is no longer shared, so share it again there.",
      ],
    },
    {
      id: "share-files",
      title: "Sharing files",
      who: "Leads and managers of the project",
      body: [
        {
          steps: [
            "Open the file under **Files** in the project.",
            "Under **Versions**, press **Share with client** beside the version they should have.",
          ],
        },
        "You share one version, not the file as a whole. If you add a newer version, the client still sees the old one until you share the new one too. **Stop sharing** hides a version again. More in [Files](files).",
      ],
    },
    {
      id: "write",
      title: "Writing to the client",
      body: [
        "When you write a comment on a project that has a client, choose **Who sees it**: **Only your team**, or **Your team and the client**. At first it is only your team. Replies are seen by the same people as the comment they answer.",
        {
          careful:
            "Read the button before you press it. It says **Comment to the team** or **Comment to the client**. Who sees a comment cannot be changed afterwards.",
        },
        "The client can write too, on the project, on a shared task and on a shared file. Everyone in the project can read it. See [Comments](comments).",
      ],
    },
    {
      id: "ask",
      title: "Asking for approval",
      who: "Leads and managers of the project",
      body: [
        "You can ask the client to approve a milestone, or one version of a file. Other tasks cannot be approved. Make the task a milestone first if it needs that.",
        {
          steps: [
            "Open the milestone and press **Ask for approval** in the part called **Client**. For a file, press it beside the version.",
            "Write a **Note to the client** about what they should look at.",
            "Set **Answer wanted by** if there is a day. The client sees it. Stratum sends no reminder.",
            "Press **Ask for approval**.",
          ],
        },
        "The milestone or file is shared if it was not yet, and every client on the project gets an email. At least one client has to be on the project, or be invited to it.",
        {
          note: "The first client who answers decides for all of them. There can be one open question at a time about the same milestone or file.",
        },
      ],
    },
    {
      id: "answers",
      title: "The answer, and further rounds",
      body: [
        {
          terms: [
            ["Waiting for the client", "Nobody has answered yet."],
            ["Approved", "A client said yes, in their own name."],
            ["Changes asked for", "A client wants something changed, and says what."],
            ["Taken back", "You took the question back before it was answered."],
          ],
        },
        "The leads of the project and the person who asked are notified of the answer. A client cannot take an answer back.",
        "After changes, ask once more. For a milestone, press **Ask again**. For a file, add a new version and ask for approval of that one. Each round stays on the **Client** page, with the note, who asked, who answered, when, and what they said.",
      ],
    },
    {
      id: "take-back",
      title: "Taking a question back",
      who: "Leads and managers of the project",
      body: [
        "Press **Take the question back** on the **Client** page, and then **Take it back**. The client can no longer answer. What you shared for it stays shared until you stop sharing it.",
        "Stratum also takes back an open question about a milestone by itself, because the client would otherwise answer about something else. That happens when you do one of these:",
        {
          list: [
            "Change its name or its due date.",
            "Stop sharing it.",
            "Cancel it, move it to the trash, or move it to another project.",
          ],
        },
        "Ask again after that. An answer that was already given stays on record.",
      ],
    },
    {
      id: "must-approve",
      title: "Not done without approval",
      who: "Leads and managers of the project",
      body: [
        "On a milestone you can tick **Not done before the client approves it**. Nobody can then give it a done status until the client has approved. Ticking it does not ask the client. Press **Ask for approval** for that.",
      ],
    },
    {
      id: "record",
      title: "What is recorded",
      body: [
        "What you share with a client and stop sharing is kept on the [audit log](audit-log).",
      ],
    },
  ],
};
