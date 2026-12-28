import type { DocPage } from "../words.ts";

export const budget: DocPage = {
  slug: "budget",
  title: "Budgets and expenses",
  glyph: "budget",
  about: "What a project may cost, how much of it is used, and what was spent besides time.",
  sections: [
    {
      id: "who",
      title: "Who sees the money",
      body: [
        "Everything about money is on the **Budget** page of the project. For contributors the same page is called **Expenses**, and shows only what they spent themselves.",
        {
          table: {
            head: ["Role on the project", "Sees", "May do"],
            rows: [
              [
                "Lead",
                "Budget, rates and all expenses",
                "Set the budget and the project's rates, approve expenses, add their own",
              ],
              ["Manager", "Budget, rates and all expenses", "Approve expenses, add their own"],
              ["Contributor", "Their own expenses", "Add expenses"],
              ["Viewer", "None of it", "Nothing here"],
              ["Client", "None of it", "Nothing here"],
            ],
          },
        },
        "Owners and administrators of the organization see the budget only of projects on which they are a lead or a manager.",
        {
          note: "Setting a budget belongs to the trial and to the Business and Enterprise plans. On the Team plan a budget that is there can be read, but not changed. Expenses work on every plan. See [Your plan](plan).",
        },
      ],
    },
    {
      id: "set",
      title: "Setting a budget",
      who: "Leads of the project",
      body: [
        {
          steps: [
            "Open the **Budget** page and press **Set a budget**, or **Change budget** if there is one.",
            "Say how **The client pays**.",
            "Check the **Currency**.",
            "Under **Budget in**, choose **Money**, **Hours** or **Nothing agreed yet**, and write the amount or the hours. The least is one hour.",
            "Under **Tell leads and managers at**, write the levels at which you want to be warned.",
            "Press **Save budget**.",
          ],
        },
        "You can change it at any time. An archived project cannot be changed. To take a budget away, choose **Nothing agreed yet**.",
      ],
    },
    {
      id: "kinds",
      title: "How the client pays",
      body: [
        {
          terms: [
            [
              "Billed by the hour",
              "Billable hours are worth their [rate](rates), and are exported for billing at that rate. A project without a budget counts as this.",
            ],
            [
              "Fixed price",
              "You agreed on one amount. The **Budget** page still shows what the hours are worth, so you can compare. For billing, hours are exported at zero and expenses at what they cost. The agreed price itself is not in the export, so add it to your invoice.",
            ],
            [
              "Not billed",
              "Nobody pays, such as for your own work. All time and expenses count in the budget, billable or not, and nothing of the project goes to **Billing**.",
            ],
          ],
        },
      ],
    },
    {
      id: "money-or-hours",
      title: "Money or hours",
      body: [
        {
          table: {
            head: ["Budget in", "What uses it up"],
            rows: [
              [
                "Money",
                "Billable time at its rate, and billable expenses. On a project that is not billed, all of both",
              ],
              ["Hours", "All time worked, billable or not. Expenses do not count"],
            ],
          },
        },
        "Everything written down counts, approved or not. So the budget shows where you are today, not where you were at the last approval.",
        {
          note: "Hours without a rate count as hours but not as money. The page then says how much time has no rate. Add one under **Rates** below, or the money shown is too low.",
        },
      ],
    },
    {
      id: "read",
      title: "Reading the page",
      who: "Leads and managers of the project",
      body: [
        "The bar shows how much of the budget is used, and the line above it how much is left or over. The ticks on the bar are your warning levels.",
        {
          terms: [
            ["Time", "All hours worked, how many are billable, and how many are approved."],
            [
              "Worth",
              "What that time comes to at its rates. Each entry is rounded by itself, so the sum is the same as on the billing export.",
            ],
            ["Expenses", "What was spent besides time and counts in this budget."],
          ],
        },
        "Under **Rates** are the rate cards this project uses, the strongest first. See [Which rate counts](rates#which-wins).",
        "The page shows what is used up to now. It does not predict where the project will end.",
      ],
    },
    {
      id: "warnings",
      title: "Warnings",
      who: "Leads and managers of the project",
      body: [
        "At first the levels are 80 and 100 percent. You can set up to ten, as whole percents between 1 and 500, separated by commas.",
        {
          list: [
            "When the use reaches a level, all leads and managers of the project are notified. If it passes several at once, they are told of the highest.",
            "Each level is told once. If the use falls below it again, for example because you raised the budget, it can be told again.",
            "From the first level on, a line on every page of the project says how much is used, for those who may see the budget.",
          ],
        },
        "A warning stops nothing. People can still write time down when the budget is used up.",
      ],
    },
    {
      id: "currency",
      title: "Currency",
      body: [
        "A project counts in one currency. It is the one set in the budget. Without a budget it is that of the client.",
        {
          list: [
            "A project with neither a client nor a budget may have no currency. Then no expenses can be added, and the page says so.",
            "Once a project has expenses, or approved time with a rate, the currency of its budget can no longer be changed to another.",
            "If a client starts to pay in another currency, projects with a budget or with recorded money keep theirs.",
          ],
        },
      ],
    },
    {
      id: "add-expense",
      title: "Adding an expense",
      who: "Leads, managers and contributors",
      body: [
        "An expense is something you paid for the project, such as a train ticket or a licence.",
        {
          steps: [
            "Open the project and go to **Budget**, or **Expenses** if you are a contributor.",
            "Press **Add expense**.",
            "Write **What for** and the **Amount**, in the currency of the project. Convert it yourself if you paid in another one.",
            "Set the **Day**. It cannot be in the future.",
            "Untick **Billable to the client** if the client does not pay for it.",
            "Add the receipt if you have one, and press **Save expense**.",
          ],
        },
        "Until it is approved you can press **Change** beside your own expense, or delete it from there.",
        { careful: "A deleted expense cannot be brought back, and its receipt goes with it." },
      ],
    },
    {
      id: "receipts",
      title: "Receipts",
      body: [
        "An expense can have one receipt, a file or a photo. In the expense, use **Add receipt**, **Replace receipt** or **Take off**. Wait until it is sent before you save.",
        "Every receipt is checked for viruses first. After that, **Receipt** beside the expense saves it to your device. Only you and the leads and managers of the project can open it. Clients never see receipts, and they are not in the [files](files) of the project.",
      ],
    },
    {
      id: "approve-expenses",
      title: "Approving expenses",
      who: "Leads and managers of the project",
      body: [
        "Look at the receipt, then press **Approve** beside the expense. It can no longer be changed or deleted, and if it is billable it appears under [Billing](billing).",
        {
          list: [
            "You cannot approve your own expenses. The one exception is when nobody else in the organization leads or manages a project.",
            "**Take back** opens an approved expense again, as long as it was not billed.",
            "There is no way to return an expense with a reason. Talk to the person, who can change it until you approve it.",
          ],
        },
        {
          note: "Nobody is notified of new expenses. Look at this page before you bill.",
        },
      ],
    },
  ],
};
