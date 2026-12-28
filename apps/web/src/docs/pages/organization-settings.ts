import type { DocPage } from "../words.ts";

export const organizationSettings: DocPage = {
  slug: "organization-settings",
  title: "Organization settings",
  glyph: "settings",
  about: "The name, security rules, working days, email domains, support, exports and closing.",
  sections: [
    {
      id: "name",
      title: "Name",
      who: "Owners and administrators",
      body: [
        "All settings on this page are under **Settings** in the menu. Members and clients see the name of the organization on screen and in emails. Change it and choose **Save name**. Links to your projects keep working.",
      ],
    },
    {
      id: "security-rules",
      title: "Security rules",
      who: "Owners and administrators",
      body: [
        "These rules count when someone opens this organization. Other organizations they belong to are not affected.",
        {
          terms: [
            [
              "Everyone signs in with two factors",
              "A passkey counts as two. So does a password with its code. Whoever has less is helped to set it up on their next visit. You need two factors yourself before you can ask it of others.",
            ],
            [
              "Sign in again after",
              "From 8 hours to 30 days, or **No limit**. It counts from the last time someone proved it was them, also while they are working.",
            ],
          ],
        },
        "Choose **Save rules**. They count at once, also for people who are working now.",
        {
          note: "People who come in through [single sign-on](single-sign-on) follow the rules of that system. The time under **Sign in again after** counts for them too.",
        },
      ],
    },
    {
      id: "new-projects",
      title: "New projects",
      who: "Owners and administrators",
      body: [
        "With **Members can create projects** ticked, every member can start one and becomes its lead. Without it, only owners and administrators can. It is saved as soon as you change it, and does nothing to projects that are already there.",
      ],
    },
    {
      id: "working-days",
      title: "Working days",
      who: "Owners and administrators",
      body: [
        "A calendar says on which weekdays people work and which days are holidays. Plans count only working days. Without a calendar, that is Monday to Friday.",
        {
          steps: [
            "Choose **Add calendar** and give it a name.",
            "Tick the working days.",
            "Under **Public holidays of**, choose a country and, where it matters, a region. That adds this year and the two after it.",
            "Add any other day off with its date and what it is.",
            "Save the calendar.",
          ],
        },
        "No task moves by itself when you change a calendar. New dates count with it from then on. See [Planning](planning).",
      ],
    },
    {
      id: "domains",
      title: "Email domains",
      who: "Owners and administrators",
      body: [
        "Prove that a domain is yours, and people with an address there can find this organization. It is also what [single sign-on](single-sign-on) needs.",
        {
          steps: [
            "Enter the domain, such as `studio.com`, and choose **Add domain**.",
            "Add the TXT record that is shown, with its name and its value, where you manage the domain.",
            "Choose **Check the record**. It can take an hour before the record can be seen.",
          ],
        },
        "Once it says **Proven**, choose what people with an address there may do:",
        {
          terms: [
            ["Only by invitation", "The domain opens nothing by itself. This is how it starts."],
            [
              "Can ask to join",
              "They ask under **Your organizations**, and an owner or administrator [decides](people-and-teams#requests).",
            ],
            [
              "Can join by themselves",
              "They become a member without asking, as long as your plan has room.",
            ],
          ],
        },
        {
          list: [
            "Domains of public email services are refused.",
            "A domain can be proven by one organization only.",
            "Leave the record in place. We look every week, and warn you when it is missing. After 7 days without it, the domain no longer counts as proven.",
            "Removing a domain leaves everyone who joined through it in the organization.",
            "The last proven domain cannot be removed while single sign-on is connected.",
          ],
        },
      ],
    },
    {
      id: "support",
      title: "Help from support",
      who: "Owners allow it, owners and administrators can end it",
      body: [
        "Our support cannot see what is in your organization. If you need help with something they have to look at, an owner can allow it.",
        {
          steps: [
            "Choose **Let support look**.",
            "Choose for how long: 1 hour, 4 hours or 24 hours.",
            "Choose **Allow**. All owners get an email.",
          ],
        },
        "They can read everything, private projects too, and change nothing. They see the names of files, not the files. It ends by itself, and **End it now** ends it sooner. The [audit log](audit-log) shows each time they looked and at what.",
      ],
    },
    {
      id: "export",
      title: "Export everything",
      who: "Owners and administrators",
      body: [
        "This makes a ZIP of the whole organization: all tables as JSON and CSV, all files with every version, and a description of the format.",
        {
          steps: [
            "Choose **Export everything** and confirm. The owners get an email about it.",
            "You can leave the page while it is being made. You get an email when it is ready.",
            "Choose **Download**. It can be fetched for 7 days, then it is removed.",
          ],
        },
        "One export is made at a time, and you can ask for five a day. It still works after your plan has ended.",
        {
          careful:
            "The file holds all private projects, hours, rates and the audit log. Whoever has it can read all of it, so keep it somewhere safe.",
        },
        "To take along a single project, use the export of that [project](projects).",
      ],
    },
    {
      id: "close",
      title: "Close the organization",
      who: "Owners",
      body: [
        "**Close the organization** says what will happen and asks you to type its name.",
        {
          list: [
            "Everyone loses access at once.",
            "A subscription is cancelled right away. What is already paid is not refunded.",
            "For 30 days an owner can take it back, and can still export everything. You get a reminder 7 days before the end.",
            "Taking it back does not bring back the subscription. See **Plan** for that.",
          ],
        },
        {
          careful:
            "After 30 days everything in it is deleted, and nobody can bring it back. Only the audit log is kept longer, see [How long it is kept](audit-log#how-long).",
        },
      ],
    },
  ],
};
