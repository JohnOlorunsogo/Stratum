import type { DocPage } from "../words.ts";

export const gettingStarted: DocPage = {
  slug: "getting-started",
  title: "Getting started",
  glyph: "play",
  about: "What Stratum does, and the way from a new account to a plan your team can work from.",
  sections: [
    {
      id: "what-it-is",
      title: "What Stratum is",
      body: [
        "Stratum is for firms that deliver projects for clients: studios, agencies, consultants, engineers and the like. It keeps four things together that often live in four different places.",
        {
          terms: [
            ["The plan", "Projects, tasks, dates and who does what."],
            ["Time", "The hours your people write down, and the weeks a manager approves."],
            ["The budget", "What a project may cost, what it has cost, and what can be invoiced."],
            ["The client's approval", "What your client agreed to, when, and which version."],
          ],
        },
        "They are layers of one project. An hour belongs to a task, a task uses up the budget, and a client approves the task or the file that came out of it.",
      ],
    },
    {
      id: "account",
      title: "Make an account",
      body: [
        {
          steps: [
            "Open **Create an account** on the sign-in page and enter your email. Use your work address if you have one.",
            "Open the link in the email, in the same browser. It works for 24 hours.",
            "Enter your name, then choose how you will sign in. A passkey is the quickest. A password works too, always together with a code from an authenticator app on your phone.",
            "Keep the recovery codes you are given somewhere safe. They get you back in when you lose your phone.",
          ],
        },
        "Were you invited by a colleague? Then open the link in that invitation instead, and you join their organization as you make your account. More about signing in is under [Your account](your-account).",
      ],
    },
    {
      id: "organization",
      title: "Start an organization",
      body: [
        "An organization is your firm. All projects, people, clients and hours belong to one.",
        {
          steps: [
            "On **Your organizations**, type the name of your firm under **Start a new one**.",
            "Press **Create organization**. You are its owner.",
          ],
        },
        {
          note: "Look at the top of **Your organizations** first. If your firm is there already, under **Waiting for you**, join it rather than starting a second one.",
        },
      ],
    },
    {
      id: "first-project",
      title: "Plan the first project",
      body: [
        {
          steps: [
            "Press **New project** in the menu.",
            "Give it a name. Its code, such as `WEB`, is put before the number of every task.",
            "Under **Start from**, choose a template. You can look inside each one before you decide. A blank project or a copy of an earlier one works too.",
            "Choose the day it starts. Every date in the plan follows from it.",
            "Say who takes each role of the template, or leave that for later.",
            "Choose the client, and who in your firm can see the project.",
            "Press **Create project**.",
          ],
        },
        "You now have a list of dated tasks. Open **Gantt** to see them in time. [Projects](projects), [Tasks](tasks) and [Planning in time](planning) go on from here.",
      ],
    },
    {
      id: "team",
      title: "Bring in the team",
      who: "Owners and administrators",
      body: [
        "Open **People** in the menu and invite colleagues by email. Then add them to the project under its **Members** tab. Each of them finds their own tasks under **My Work**.",
        "Who may do what is decided twice: by a role in the organization and a role in each project. See [Who can do what](roles).",
      ],
    },
    {
      id: "every-week",
      title: "A week in Stratum",
      body: [
        {
          table: {
            head: ["Who", "What they do", "Where"],
            rows: [
              [
                "Everyone",
                "Work on tasks, talk about them, write down hours",
                "[My Work](my-work), [My time](time)",
              ],
              [
                "Project leads",
                "Keep the plan true, say how the project is doing, approve weeks",
                "[Projects](projects), [Approvals](time-approvals)",
              ],
              [
                "Clients",
                "See what is shared with them, answer what waits for them",
                "[Their portal](client-portal)",
              ],
              [
                "Project leads, again",
                "Take approved hours and expenses to an invoice",
                "[Billing](billing)",
              ],
            ],
          },
        },
      ],
    },
    {
      id: "next",
      title: "Where to read on",
      body: [
        {
          list: [
            "New to the screens? [Finding your way](finding-your-way) explains the menu, the search and the keyboard.",
            "Moving from another tool? [Import your tasks](import) from a spreadsheet.",
            "Responsible for the whole firm? Begin with [Organization settings](organization-settings) and [Who can do what](roles).",
            "Curious what happens underneath? Read [How the system works](how-it-works).",
          ],
        },
      ],
    },
  ],
};
