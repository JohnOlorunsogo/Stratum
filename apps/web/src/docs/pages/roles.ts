import type { DocPage } from "../words.ts";

export const roles: DocPage = {
  slug: "roles",
  title: "Who can do what",
  glyph: "lock",
  about: "The roles in an organization and on a project, and everything each of them opens.",
  sections: [
    {
      id: "two-kinds",
      title: "Two kinds of roles",
      body: [
        "Everyone has one role in the organization: owner, administrator, member or guest. It says what they may do with people, settings and money.",
        "On each project people have a second role: lead, manager, contributor, viewer or client. It says what they may do with the work in it. The same person can lead one project and only watch another.",
        "If someone is on a project both by name and through a team, the stronger role counts.",
        {
          note: "A strong role in the organization does not open private projects. An owner who is not on one sees only its name and its leads.",
        },
      ],
    },
    {
      id: "organization",
      title: "Roles in the organization",
      body: [
        {
          table: {
            head: ["What", "Owner", "Administrator", "Member", "Guest"],
            rows: [
              ["See colleagues, teams, clients and templates", "Yes", "Yes", "Yes", "No"],
              ["Create projects", "Yes", "Yes", "If the settings allow it", "No"],
              ["Add a client", "Yes", "Yes", "Yes", "No"],
              ["Change a client", "Yes", "Yes", "If they lead a project of that client", "No"],
              ["Remove a client", "Yes", "Yes", "No", "No"],
              ["Rename or remove a template", "Yes", "Yes", "Those they made", "No"],
              ["Make API keys", "Yes", "Yes", "Yes", "No"],
              ["End API keys of others", "Yes", "Yes", "No", "No"],
              ["Invite, change and remove people", "Yes", "Yes, except owners", "No", "No"],
              ["Make and change teams", "Yes", "Yes", "No", "No"],
              ["Change settings, domains and calendars", "Yes", "Yes", "No", "No"],
              ["Set rates and job roles", "Yes", "Yes", "No", "No"],
              ["Enter time off for others", "Yes", "Yes", "No", "No"],
              ["Restore a deleted project", "Yes", "Yes", "No", "No"],
              ["Take access to a private project", "Yes", "Yes", "No", "No"],
              ["Export everything", "Yes", "Yes", "No", "No"],
              ["End the access of support", "Yes", "Yes", "No", "No"],
              ["Allow support to look", "Yes", "No", "No", "No"],
              ["Connect single sign-on", "Yes", "No", "No", "No"],
              ["Change the plan and pay", "Yes", "With Billing", "With Billing", "No"],
              ["Read the audit log", "With Auditor", "With Auditor", "With Auditor", "No"],
              ["Make someone an owner, or give extras", "Yes", "No", "No", "No"],
              ["Close the organization", "Yes", "No", "No", "No"],
            ],
          },
        },
        "**Billing** and **Auditor** are extras that an owner gives to a person, see [Give someone a role](people-and-teams#roles). Whoever creates an organization starts with Auditor.",
      ],
    },
    {
      id: "project",
      title: "Roles on a project",
      body: [
        {
          table: {
            head: ["What", "Lead", "Manager", "Contributor", "Viewer", "Client"],
            rows: [
              ["See the whole project", "Yes", "Yes", "Yes", "Yes", "No"],
              ["See what is shared with the client", "Yes", "Yes", "Yes", "Yes", "Yes"],
              ["Add a task for themselves", "Yes", "Yes", "Yes", "No", "No"],
              ["Give a task to someone else", "Yes", "Yes", "No", "No", "No"],
              ["Change any task", "Yes", "Yes", "Those they own or help with", "No", "No"],
              ["Delete any task", "Yes", "Yes", "Their own", "No", "No"],
              [
                "Change several tasks at once",
                "Yes",
                "Yes",
                "Those they own or help with",
                "No",
                "No",
              ],
              ["Plan: dependencies and moving dates", "Yes", "Yes", "No", "No", "No"],
              ["Change labels and shared views", "Yes", "Yes", "No", "No", "No"],
              ["Write internal comments", "Yes", "Yes", "Yes", "No", "No"],
              ["Write to the client", "Yes", "Yes", "Yes", "No", "Yes"],
              ["Delete comments of others", "Yes", "Yes", "No", "No", "No"],
              ["Add files", "Yes", "Yes", "Yes", "No", "No"],
              ["Rename and delete files", "Yes", "Yes", "Those they added", "No", "No"],
              ["Log time and expenses", "Yes", "Yes", "Yes", "No", "No"],
              ["Approve time and expenses", "Yes", "Yes", "No", "No", "No"],
              ["See the budget and billing", "Yes", "Yes", "No", "No", "No"],
              ["Change the budget and project rates", "Yes", "No", "No", "No", "No"],
              ["Share with the client and ask for approval", "Yes", "Yes", "No", "No", "No"],
              ["Approve what was asked", "No", "No", "No", "No", "Yes"],
              ["Add people and invite clients", "Yes", "No", "No", "No", "No"],
              ["Change statuses, fields and project settings", "Yes", "No", "No", "No", "No"],
              ["Archive, delete and export the project", "Yes", "No", "No", "No", "No"],
              ["Save the project as a template", "Yes", "No", "No", "No", "No"],
            ],
          },
        },
        "The last person who leads a project cannot give that up before someone else leads it too. A team alone is not enough. When a last lead leaves the organization, owners and administrators find the project under **All projects** and can take access.",
        "Nobody approves their own time or expenses, unless there is nobody else who could.",
      ],
    },
    {
      id: "private",
      title: "Private projects and open ones",
      body: [
        {
          terms: [
            ["Private", "Only the people and teams on the project see it."],
            [
              "Open to the organization",
              "Every owner, administrator and member can read it, as a viewer can. To change something they need a role on it. Guests never see it this way.",
            ],
          ],
        },
        "Owners and administrators find private projects they are not on under **All projects**, in **For administrators**. They see the name and the leads, nothing else. **Take access** makes them a lead.",
        {
          note: "Taking access is never silent. The other leads see it in the list of members, with the date, and the audit log records it.",
        },
      ],
    },
    {
      id: "not-found",
      title: "Why it says that something is not there",
      body: [
        "If you may not see something, Stratum answers as if it did not exist. You get the same page for a private project, a deleted one and an address with a typing mistake.",
        "That is on purpose. A page saying that you may not see this would tell you that there is something to see. So nobody can find out by guessing addresses which projects or clients an organization has.",
        "If you can see something but may not change it, you are told so in plain words. In most places the button for it is not there at all.",
        "If a colleague sends you a link that says there is nothing here, ask them which project it is in, and ask its lead to add you.",
      ],
    },
    {
      id: "changes",
      title: "When a role changes",
      body: [
        "A new role counts at once, also for someone who is working at that moment. When someone is removed from the organization, the pages they have open close within a minute. API keys follow the person who made them: they can never do more than that person can at that moment.",
      ],
    },
  ],
};
