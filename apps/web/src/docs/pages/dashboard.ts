import type { DocPage } from "../words.ts";

export const dashboard: DocPage = {
  slug: "dashboard",
  title: "Dashboard",
  glyph: "overview",
  about: "How the projects, the team and the clients stand, on one page.",
  sections: [
    {
      id: "who",
      title: "Who has one",
      who: "Owners and administrators",
      body: [
        "Owners and administrators find **Dashboard** at the top of the menu. The two are not the same. An owner's begins with the projects that need a look. An administrator's begins with what waits for them, such as people who ask to join.",
        "Members and clients have no dashboard. They begin with [My Work](my-work).",
        "The page fetches new figures by itself every few minutes, so it can stay open on a second screen.",
      ],
    },
    {
      id: "read",
      title: "Reading it",
      body: [
        "Point at a bar to read what it stands for. With the keyboard, press `Tab` until you reach it. **Table** shows the same figures as rows.",
        {
          terms: [
            [
              "Projects",
              "Those in trouble come first. The blue bar is the share of tasks done, and the line across it is the share of the time that is gone. A bar short of its line is behind.",
            ],
            [
              "Needs a look",
              "Off track, at risk, or under way with nobody having said how it goes. A lead says so on the **Overview** page of [the project](projects).",
            ],
            ["Tasks finished and added", "Week by week, for 12 weeks. The last week is not over."],
            [
              "Waiting for clients",
              "Tasks that wait for a client, and approvals they have not answered.",
            ],
            ["Milestones ahead", "Those due in the next five weeks, and late ones of this week."],
            [
              "Ready to bill",
              "Approved time and expenses that are not in a [billing export](billing) yet.",
            ],
          ],
        },
        "A budget turns red from 90%. Amounts in different currencies are never added up.",
      ],
    },
    {
      id: "to-see-to",
      title: "To see to",
      who: "Owners and administrators",
      body: [
        "This is a list of what only an administrator can settle. Each line has a button that leads there.",
        {
          list: [
            "People who ask to join",
            "People who are locked out",
            "People who sign in with a password alone",
            "Projects without a lead",
            "Invitations that end within 3 days, or have ended",
            "API keys that end within 14 days",
          ],
        },
        "In an organization without administrators, the owners see it on their own dashboard.",
      ],
    },
    {
      id: "people",
      title: "Nothing about one person",
      body: [
        "Hours and timesheets are shown by team, never by person. A team of fewer than three is counted under **Others**. With fewer than three people in the whole organization, these parts stay empty.",
      ],
    },
    {
      id: "private",
      title: "Private projects",
      body: [
        "Private projects you are not on are left out of every figure. A line at the foot of the page says how many there are. So two people can see different totals on the same day. See [Roles](roles#private).",
      ],
    },
    {
      id: "administrators",
      title: "Choosing what administrators see",
      who: "Owners",
      body: [
        {
          steps: [
            "Open **Dashboard** and press **What administrators see**.",
            "Switch each part on or off. It holds at once, for all administrators.",
            "For **Budgets**, choose **Off**, **Percent only** or **Amounts**.",
            "Press **See their dashboard** to look at the result.",
          ],
        },
        "What is off is not sent to administrators at all. At first, hours, clients and everything about money are off.",
        {
          note: "This changes only the dashboard. What administrators may open elsewhere, such as **Rates**, stays the same. Your plan and payments are never on their dashboard.",
        },
        "Each change is written to the [audit log](audit-log).",
      ],
    },
  ],
};
