import type { DocPage } from "../words.ts";

export const rates: DocPage = {
  slug: "rates",
  title: "Rates and working calendars",
  glyph: "rates",
  about: "What an hour is worth, for whom and from when, and which days count as working days.",
  sections: [
    {
      id: "what-for",
      title: "What rates are for",
      body: [
        "A rate says what one hour of work is billed at. With it, Stratum turns hours into money: in the [budget](budget) of a project and in the [billing export](billing).",
        {
          note: "There is one kind of rate, the one the client pays. Stratum keeps no salaries or internal costs, and does not work out a margin.",
        },
        "Rates are kept on rate cards. A card holds any number of rates in one currency.",
        {
          terms: [
            ["Usual rates", "For all work, unless a client or a project says otherwise."],
            ["Rates of a client", "For every project of that client."],
            ["Rates of a project", "For that project alone."],
          ],
        },
        {
          note: "Adding and changing rates belongs to the trial and to the Business and Enterprise plans. On the Team plan, rates that are there can be read and removed, but not changed. See [Your plan](plan).",
        },
      ],
    },
    {
      id: "who",
      title: "Who sees and changes them",
      body: [
        {
          table: {
            head: ["Card", "Where it is", "Who changes it"],
            rows: [
              ["Usual rates", "**Rates** in the menu", "Owners and administrators"],
              [
                "A client's",
                "The page of the client, under **Rates**",
                "Owners and administrators",
              ],
              [
                "A project's",
                "The **Budget** page of the project, under **Rates**",
                "Leads of the project",
              ],
            ],
          },
        },
        "Leads and managers see on the **Budget** page every card their project uses. In the usual rates and those of the client, they do not see rates of people who are not on the project, unless they are owners or administrators. Contributors, viewers and clients see no rates at all.",
      ],
    },
    {
      id: "add",
      title: "Setting rates",
      body: [
        {
          steps: [
            "Go to the card and press **Add rates**, or **Change rates** if it has some.",
            "Under **For**, choose a person, a job role, or **Everyone else**.",
            "Write the amount for **An hour**. The currency is that of the card. `0` is allowed, for work that costs nothing.",
            "Set the day **From** which it counts.",
            "Press **Add rate** for the next one, and **Save rates** at the end.",
          ],
        },
        "Time that is not approved takes the new rates at once, and budgets change with it. Approved time keeps the rate it had.",
        "**Everyone else** covers all who have neither a rate of their own nor a job role with one on this card. A card with only that one rate is a good start.",
      ],
    },
    {
      id: "which-wins",
      title: "Which rate counts",
      body: [
        "For each entry Stratum looks for one rate, in this order.",
        {
          steps: [
            "The card: that of the project first, then that of its client, then the usual rates. The first card that says anything about the person on that day is the one, and the others are not looked at.",
            "On that card: the person's own rate first, then that of their job role, then **Everyone else**.",
            "Of these: the newest rate that had begun on the day of the work.",
          ],
        },
        "Only cards in the currency of the project count.",
        {
          careful:
            "A project card with a rate for **Everyone else** covers everybody. A personal rate on the client's card or in the usual rates then no longer counts on this project. Repeat it on the project card if it should.",
        },
        "If no rate fits, the hours still count as hours, but not as money. The **Budget** page says how much time has no rate, and **Billing** does not export the project until it has one.",
      ],
    },
    {
      id: "raise",
      title: "Raising a rate",
      body: [
        "Do not write over the old amount. Add a new rate for the same person or role, with the day it begins. Work before that day keeps the old rate, and work from that day on gets the new one. A rate that has yet to begin is marked **to come**.",
        "If you change the old amount instead, all time under it that is not approved yet changes too, also of earlier months. Two rates for the same person or role cannot begin on the same day.",
      ],
    },
    {
      id: "remove",
      title: "Removing a rate card",
      body: [
        "**Remove** takes a card away with all its rates. Time that is not approved yet takes its rate from the next card. Approved time keeps what it had.",
        {
          careful:
            "A card that was removed cannot be brought back. You would have to enter it again.",
        },
      ],
    },
    {
      id: "currencies",
      title: "Several currencies",
      who: "Owners and administrators",
      body: [
        "Each currency needs its own usual rates. Stratum never converts one currency into another.",
        {
          steps: [
            "Open **Rates**. Under **Usual rates** you are told when a client pays in a currency that has no rates yet.",
            "Choose it in **Add rates in another currency**.",
            "Press **Add rates** on the new card and fill it in.",
          ],
        },
        "The currency of a project comes from its budget. Without one, it is that of its client. See [Currency](budget#currency).",
      ],
    },
    {
      id: "job-roles",
      title: "Job roles",
      who: "Owners and administrators",
      body: [
        "A job role, such as Designer or Senior engineer, lets you set one rate for many people. It only sets what an hour costs, and has nothing to do with what someone [may do](roles).",
        {
          steps: [
            "Open **Rates**. Under **Job roles**, write a name in **New job role** and press **Add**.",
            "Under **Who has which role**, press **Change** beside a person.",
            "Choose the **Job role** and the day **From** which they have it, then press **Save**.",
            "Set a rate for the role on any card.",
          ],
        },
        "A person has one job role at a time. When it changes, add the new one with its day. Work before that day still counts under the old role. **Remove** beside a role in this window takes it away at once.",
        "A job role that people or rate cards still use cannot be removed. Take it off them first, or use **Rename**.",
      ],
    },
    {
      id: "calendars",
      title: "Working calendars",
      who: "Owners and administrators",
      body: [
        "A calendar says which days are working days. Plans count only those, and skip the holidays. Without a calendar, that is Monday to Friday. Calendars have no effect on time: you can write hours down on any day.",
        {
          steps: [
            "Open **Settings**. Under **Working days**, press **Add calendar**.",
            "Give it a **Name** and tick its **Working days**. At least one is needed.",
            "Leave **Use it for every project that has not picked another** ticked if it is the usual one. Only one calendar can be that.",
            "Add the holidays, then press **Save calendar**.",
          ],
        },
        "A lead can choose another calendar for one project under **Setup**, in [the project](project-setup). That choice is there once the organization has a calendar.",
        {
          note: "Saving or removing a calendar moves no task by itself. Projects that used a removed calendar go by the usual one.",
        },
        "An organization can have up to 50 calendars.",
      ],
    },
    {
      id: "holidays",
      title: "Holidays",
      who: "Owners and administrators",
      body: [
        {
          steps: [
            "In the calendar, choose a country in **Public holidays of**, and a **Region** if it has some.",
            "Press **Add public holidays**. Those of this year and the next two are added to the list.",
            "For a day of your own, fill in **Another day off** and **What it is**, and press **Add day off**.",
            "Look through the list, **Remove** what does not apply, and press **Save calendar**.",
          ],
        },
        {
          careful:
            "Some holidays are set by the moon or by decree, and can still change. Check the list. After three years, add the public holidays again.",
        },
      ],
    },
    {
      id: "time-off",
      title: "Time off",
      body: [
        "Days on which one person is away do not belong in a calendar. Enter your own under **Time off** on [your account page](your-account). Owners and administrators can also do it for someone else under **People**.",
        "Set the **First day off**, and the **Last day off** if it is more than one day, then press **Add time off**. One entry covers up to a year. Plans then keep these days free of that person's work. Colleagues see only that dates move, not why.",
      ],
    },
  ],
};
