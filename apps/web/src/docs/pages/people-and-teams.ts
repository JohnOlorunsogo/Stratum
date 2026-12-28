import type { DocPage } from "../words.ts";

export const peopleAndTeams: DocPage = {
  slug: "people-and-teams",
  title: "People and teams",
  glyph: "people",
  about:
    "Inviting colleagues, giving them a role, helping them back in, saying goodbye, and teams.",
  sections: [
    {
      id: "people",
      title: "The list of people",
      who: "Owners and administrators",
      body: [
        "**People** in the menu lists everyone in the organization, clients included. **Sign-in** says how well each account is protected:",
        {
          terms: [
            ["Two factors", "They have a passkey, or a password with an authenticator app."],
            ["One factor", "They sign in with Google or Microsoft only."],
            [
              "Locked",
              "Another organization reset how they sign in, so they are closed out here until you [let them back in](people-and-teams#unlock).",
            ],
          ],
        },
        "**Manage** opens what you can change about a person. It is not there for yourself, and only an owner can change another owner.",
      ],
    },
    {
      id: "invite",
      title: "Invite someone",
      who: "Owners and administrators",
      body: [
        {
          steps: [
            "Open **People** and enter an email address.",
            "Choose a role. Only an owner can invite another owner.",
            "Choose **Send invitation**.",
          ],
        },
        "The link works for 7 days, and only for that address. Someone who already has an account also finds the invitation under **Your organizations**.",
        "To invite up to 200 people at once, use **Choose a CSV file**. It needs a column named `email`, and may have one named `role` with `member` or `administrator`. The invitations go out at once, and you see each line that did not work and why.",
        {
          code: "email,role\nana@example.com,member\nben@example.com,administrator",
        },
        "**Invited, not here yet** lists the open invitations. **Send again** sends another email and gives 7 more days. **Withdraw** makes the link stop working.",
        {
          note: "An open invitation already takes a place in your [plan](plan#seats). Clients are not invited here but from a project, see [Client portal](client-portal).",
        },
      ],
    },
    {
      id: "requests",
      title: "People who ask to join",
      who: "Owners and administrators",
      body: [
        "If you have [proven an email domain](organization-settings#domains) and let people there ask, their requests appear on **People** under **Asking to join**. **Let in** makes them a member and sends them an email. **Refuse** keeps them out. You can still invite them later.",
      ],
    },
    {
      id: "roles",
      title: "Give someone a role",
      who: "Owners and administrators",
      body: [
        {
          steps: [
            "Choose **Manage** beside the person.",
            "Choose a **Role**, and tick what else they are allowed.",
            "Choose **Save**. It counts at once.",
          ],
        },
        {
          terms: [
            ["Owner", "Everything an administrator can do, and what only owners decide."],
            ["Administrator", "Runs people, teams, settings, rates and templates."],
            ["Member", "Works on projects."],
            [
              "Guest",
              "A client. They see only the projects they were invited to, and cannot be given another role here.",
            ],
          ],
        },
        "**Also allowed** adds something to a role. Only an owner can change it.",
        {
          terms: [
            [
              "Billing",
              "Changes the plan, sees invoices and gets the emails about payments, as an owner does.",
            ],
            [
              "Auditor",
              "Reads the [audit log](audit-log). Nobody sees it without this, owners included.",
            ],
            [
              "Finance",
              "Shown beside the role. It opens no screen by itself: rates are for owners and administrators, and budgets for the leads and managers of a project.",
            ],
          ],
        },
        "[Who can do what](roles) has the complete tables.",
      ],
    },
    {
      id: "remove",
      title: "Remove someone",
      who: "Owners and administrators",
      body: [
        {
          steps: [
            "Choose **Manage** beside the person, then **Remove from organization**.",
            "Under **Who takes over**, choose who gets their open tasks. You can leave it empty.",
            "Choose **Remove from organization** once more.",
          ],
        },
        "What happens then:",
        {
          list: [
            "They lose access at once. Screens they have open close within a minute.",
            "What they did stays, with their name.",
            "They leave every project and team, and their API keys here end.",
            "Their running timer stops and is saved. Hours they had not submitted go to the approvers.",
            "Their open tasks go to whoever takes over, in projects that person is on and in projects open to the organization.",
            "Tasks in a private project that person is not on lose their owner. The leads find them as tasks without an owner.",
          ],
        },
        {
          note: "There is no way to suspend one person. Remove them, and invite them again later if you need to. Someone who was removed cannot come back by themselves, not through your email domain and not through single sign-on.",
        },
      ],
    },
    {
      id: "reset",
      title: "Help someone who cannot sign in",
      who: "Owners and administrators",
      body: [
        "For someone who has lost every way to sign in, choose **Manage**, then **Reset their sign-in**. They get an email with a link that works for 24 hours. When they use it, their old ways to sign in are removed, and all their sessions and API keys end. Only an owner can do this for another owner.",
        {
          careful:
            "First make sure it is really them who asked, for example by calling them. Do not go by an email alone.",
        },
        "If they still have a recovery code or their authenticator app, they can [help themselves](your-account#lost-access).",
      ],
    },
    {
      id: "unlock",
      title: "Let someone back in",
      who: "Owners and administrators",
      body: [
        "When one organization resets how a person signs in, every other organization they belong to closes to them. That way nobody else can open your doors. They show as **Locked** on your list. Check with them that it was really them, then choose **Manage** and **Let them back in**.",
      ],
    },
    {
      id: "ownership",
      title: "Owners",
      who: "Owners",
      body: [
        "An organization always has at least one owner. Two are better, so one person being away never stops you. To add one, choose **Manage** and give them the role **Owner**.",
        "**Hand over ownership** does both steps at once: they become an owner and you become an administrator.",
        {
          careful: "After you hand over ownership, only an owner can give it back to you.",
        },
      ],
    },
    {
      id: "teams",
      title: "Teams",
      body: [
        "A team is a group of people you can put on a project in one step. All members see the list under **Teams**. Owners and administrators make and change them.",
        {
          steps: [
            "Choose **New team** and enter a name that no other team has.",
            "Choose its **Members**. Clients cannot be in a team.",
            "If you like, choose a **Team lead**. That is a sign to others and gives no extra rights.",
            "Choose **Create team**.",
          ],
        },
        "A lead adds the team to a project under its **Members**, in one role. Everyone in the team then has that role there. Someone who joins the team later gets its projects too, and someone who leaves the team loses those they were on only through it.",
        {
          careful:
            "Removing a team cannot be undone. Its people stay in the organization, but lose every project they were on only through it.",
        },
        {
          note: "Administrators cannot add themselves to a team that is on a private project they are not on. They [take access](roles#private) first, which the leads can see.",
        },
      ],
    },
  ],
};
