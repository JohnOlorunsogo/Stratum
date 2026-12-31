import type { DocPage } from "../words.ts";

export const plan: DocPage = {
  slug: "plan",
  title: "Your plan",
  glyph: "plan",
  about: "What each plan includes, how the price follows your people, paying and cancelling.",
  sections: [
    {
      id: "page",
      title: "The plan page",
      who: "Owners and people with Billing",
      body: [
        "**Plan** shows under **What you have** how many people, clients and files you use, how many you may have, and what your plan includes. Below that you choose, change or cancel.",
        "Only owners, and people an owner gave [Billing](people-and-teams#roles), can change the plan. For that you must have signed in a short while ago, or you are asked to confirm it is you.",
        {
          note: "If your page says **Everything** and that nothing is sold here, your Stratum has no plans and no limits of this kind, and the rest of this page does not concern you.",
        },
      ],
    },
    {
      id: "trial",
      title: "The trial",
      body: [
        "A new organization starts with a trial of 30 days. It has every feature, any number of people, 10 GB for files, and 10 clients for each person. You need no card for it.",
        "If you buy a plan during the trial, what is left of it stays free. We send an email 7 days before the trial ends, 1 day before, and when it has ended. After that the organization can be [read and not changed](plan#read-only) until you choose a plan.",
      ],
    },
    {
      id: "plans",
      title: "What each plan includes",
      body: [
        {
          table: {
            head: ["What you get", "Trial", "Team", "Business", "Enterprise"],
            rows: [
              ["People", "Any number", "Up to 50", "Any number", "Any number"],
              [
                "Files",
                "10 GB in all",
                "10 GB for each person",
                "50 GB for each person",
                "100 GB for each person",
              ],
              [
                "Clients",
                "10 for each person",
                "10 for each person",
                "10 for each person",
                "10 for each person",
              ],
              ["Projects, tasks, time and files", "Yes", "Yes", "Yes", "Yes"],
              ["Budgets and rates", "Yes", "No", "Yes", "Yes"],
              ["Approval of hours", "Yes", "No", "Yes", "Yes"],
              ["Single sign-on", "Yes", "No", "Yes", "Yes"],
              ["[AI](ai) with your own model", "Yes", "No", "Yes", "Yes"],
            ],
          },
        },
        "Enterprise is agreed with you in person, and what was agreed can differ from the table. To change it, write to us. The prices of Team and Business are on the **Plan** page.",
      ],
    },
    {
      id: "seats",
      title: "People, clients and files",
      body: [
        {
          terms: [
            [
              "People",
              "Owners, administrators and members. You pay for each of them. Open invitations count towards the limit too.",
            ],
            ["Clients", "Guests who see only their projects. They are not counted as people."],
            [
              "Files",
              "Everything stored, with all versions. The space is shared by the whole organization.",
            ],
          ],
        },
        "The price follows the number of people. When someone joins or leaves, the difference for the rest of the period is on your next invoice.",
        "At a limit, the next thing is refused: one more invitation or one more file. Nothing you have is hidden or removed.",
      ],
    },
    {
      id: "buy",
      title: "Buy a plan",
      who: "Owners and people with Billing",
      body: [
        {
          steps: [
            "Open **Plan** and choose under **Pay** whether you pay **Each year** or **Each month**.",
            "For a year, choose under **How** to pay **By card** or **By invoice, within 30 days**.",
            "Compare the plans. Each shows the price for a person and for all of you, before tax.",
            "Choose **Buy** on the one you want. For a card, a payment page of Stripe opens.",
          ],
        },
        "When you come back, the page shows your subscription as soon as the payment arrives. That can take a moment. Stratum never sees the number of your card.",
      ],
    },
    {
      id: "change",
      title: "Change to another plan",
      who: "Owners and people with Billing",
      body: [
        "Choose **Change to** on another plan, or another period under **Pay**. You see the new price and what stops working before you confirm. The change counts at once, what you paid already goes towards it, and the difference is on your next invoice.",
        "Going to a plan with less removes nothing:",
        {
          list: [
            "Budgets and rates you set stay readable, but cannot be changed.",
            "Weeks can no longer be submitted or approved.",
            "Single sign-on keeps working, but can only be loosened or removed.",
            "AI rests. Your settings for it stay.",
          ],
        },
      ],
    },
    {
      id: "invoices",
      title: "Invoices and card",
      who: "Owners and people with Billing",
      body: [
        "**Open invoices and card** leads to your page at Stripe, which takes the payments for us. There you find your invoices and the card that pays.",
      ],
    },
    {
      id: "failed",
      title: "When a payment fails",
      body: [
        "Owners and people with Billing get an email, and the **Plan** page says so. You have 14 days to put it right, for example with another card under **Open invoices and card**. Everything keeps working until then. After 14 days without a payment, the organization can be read and not changed. It opens again once you have paid.",
      ],
    },
    {
      id: "cancel",
      title: "Cancel",
      who: "Owners and people with Billing",
      body: [
        "**Cancel the subscription** ends it at the end of the period you paid for. Until then you have everything, and **Keep the subscription** takes the cancelling back. After that the organization can be read and not changed. Nothing is deleted.",
        "To have everything deleted, an owner can [close the organization](organization-settings#close).",
      ],
    },
    {
      id: "read-only",
      title: "When the plan has ended",
      body: [
        "Everything can still be read. Adding and changing is refused, and a line on every page says why. These still work:",
        {
          list: [
            "Exporting projects, billing, the audit log and everything at once.",
            "Choosing a plan, and seeing invoices.",
            "Removing people, changing roles, handing over ownership and helping someone back in.",
            "Withdrawing invitations and ending API keys.",
            "Removing a domain, and loosening or removing single sign-on.",
            "Stopping a running timer.",
            "Allowing support to look, and closing the organization.",
          ],
        },
        "As soon as you choose a plan, all of it can be changed again.",
      ],
    },
  ],
};
