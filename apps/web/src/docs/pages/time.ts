import type { DocPage } from "../words.ts";

export const time: DocPage = {
  slug: "time",
  title: "Writing down time",
  glyph: "my-time",
  about: "The timer, hours written down by hand, your week, and sending it off for approval.",
  sections: [
    {
      id: "overview",
      title: "From an hour to an invoice",
      body: [
        "Time you write down belongs to a project, and often to one task of it. It is yours to change until you submit the week. Then those who run the project look at it.",
        {
          terms: [
            ["Not submitted", "Only you can change it, and you can still delete it."],
            [
              "Waiting for approval",
              "You submitted the week. It cannot be changed, but you can take it back.",
            ],
            [
              "Approved",
              "A lead or a manager agreed. The entry never changes again. What was wrong is put right with [a correction](time#correct).",
            ],
          ],
        },
        "Hours count in the [budget](budget) of the project as soon as you save them, approved or not. Only approved time can be [billed](billing).",
        {
          note: "Leads, managers and contributors of a project may write time down on it. Viewers may not. Archived projects take no new time.",
        },
      ],
    },
    {
      id: "timer",
      title: "Running a timer",
      body: [
        "The timer counts while you work. It keeps running when you close the browser.",
        {
          steps: [
            "Open a task and choose the **Time** tab. For work without a task, open **My time** and press **Log time**, then choose the project.",
            "Write a **Note** if you want one, and untick **Billable to the client** if the client does not pay for this.",
            "Press **Start timer**. It appears at the foot of the menu on every screen.",
            "Press **Stop timer** there when you are done. The time is saved in **My time**.",
          ],
        },
        {
          list: [
            "You have one timer, across all your organizations. Starting another stops the first one and saves its time.",
            "The timer saves whole minutes, and at least one minute.",
            "All of it is saved on the day on which you started the timer, also when you work past midnight.",
            "**Discard** ends the timer without saving anything.",
          ],
        },
        "A timer that runs in another organization shows there as **In another organization**. You can stop it from where you are, and the time is saved where it belongs.",
      ],
    },
    {
      id: "forgotten",
      title: "A timer you forgot",
      body: [
        "After 10 hours the timer asks **Still working on this?** When you stop it, Stratum does not trust the clock. It asks **How long was it really?**, and saves what you answer.",
        "The answer can be up to 24 hours, and no longer than the timer ran. If you start another timer while the forgotten one runs, you are asked the same question first.",
      ],
    },
    {
      id: "by-hand",
      title: "Writing hours down by hand",
      body: [
        {
          steps: [
            "Open **My time** and press **Log time**. On a task, open its **Time** tab instead: the project and the task are then filled in.",
            "Choose the **Project**. Choose a **Task** too, or leave it empty for work on the project as a whole.",
            "Set the **Day**. It can be today or any earlier day, but not a day that has yet to come.",
            "Type the **Time worked**, add a **Note**, and choose whether it is **Billable to the client**.",
            "Press **Save time**.",
          ],
        },
        "You can type the time in several ways.",
        {
          table: {
            head: ["You type", "It means"],
            rows: [
              ["`1h 30m`", "An hour and a half"],
              ["`1.5` or `1,5`", "An hour and a half. A number by itself is hours"],
              ["`90m`", "An hour and a half"],
              ["`1:30`", "An hour and a half"],
            ],
          },
        },
        "One entry is between 1 minute and 24 hours long. A day holds up to 200 entries.",
      ],
    },
    {
      id: "note-and-billable",
      title: "The note, and billable or not",
      body: [
        "The **Note** says what you did. Those who approve your time read it, and it is part of the detailed [billing file](billing#download). Write it so that a client may read it too.",
        "**Billable to the client** is ticked at first. Untick it for hours the client does not pay for, such as your own mistakes or an internal meeting. Those hours still count as time worked, but not as money, and they are never billed.",
        {
          note: "On a project that is **Not billed**, nothing goes to the client whatever you tick here.",
        },
      ],
    },
    {
      id: "week",
      title: "Your week",
      body: [
        "**My time** shows one week, from Monday to Sunday. **Week before** and **Week after** move through the weeks, and **This week** brings you back.",
        "The ruler at the top has a bar for each day, with a mark at eight hours. Beside it are the total of the week and how much of it is billable. Below are your entries, day by day. Nobody else has this screen: it is always your own time.",
        {
          steps: [
            "To change an entry, press **Change** beside it. You can move it to another project, task or day as well.",
            "Press **Save**. If you want to be rid of it, press **Delete** in the same window.",
          ],
        },
        {
          careful: "A deleted entry cannot be brought back.",
        },
        "**Change** is there only for time that is not submitted, on projects you can still open.",
      ],
    },
    {
      id: "on-a-task",
      title: "Time on a task",
      body: [
        "The **Time** tab of a task shows how much was worked on it, against the estimate if it has one. Leads and managers see everyone's time there. You see your own.",
      ],
    },
    {
      id: "submit",
      title: "Submitting a week",
      body: [
        {
          steps: ["Open the week in **My time** and check it.", "Press **Submit week**."],
        },
        "Every entry of the week that was not submitted yet goes off, and each project gets its own part. The leads and managers of a project are told, and see only the hours on that project.",
        "You can add more time to the same week later. It is **not submitted** until you press the button again, and then joins what still waits.",
        {
          note: "Submitting and approving weeks belongs to the trial and to the Business and Enterprise plans. On the Team plan you can write time down, but not submit it. See [Your plan](plan).",
        },
      ],
    },
    {
      id: "afterwards",
      title: "What happens after you submit",
      body: [
        "The line above your days says which projects are waiting and which are approved. You are told when somebody decides.",
        {
          table: {
            head: ["What happens", "What it means for you"],
            rows: [
              [
                "You press **Withdraw to change it**",
                "Your waiting time is open again in every project where nobody has decided yet. Submit it once more when it is right",
              ],
              [
                "A project is returned",
                "**came back** and the reason stand above your week. Change the entries and submit the week again",
              ],
              ["A project is approved", "Those entries are locked, at the rate that applied then"],
            ],
          },
        },
        "One project can be approved while another comes back. They do not wait for each other. More about the other side is in [Approving time](time-approvals).",
      ],
    },
    {
      id: "correct",
      title: "Correcting approved time",
      body: [
        "Approved time stays as it was, so that a bill can always be explained. A correction adds the difference beside it, on the same day.",
        {
          steps: [
            "Press **Correct** beside the approved entry, in your week or on the task.",
            "In **It should have been**, write the right time. Write `0` to take the entry away.",
            "Set **Billable to the client** as it should have been.",
            "Give a **Reason** and press **Save correction**.",
            "Submit the week again. The correction needs an approval of its own.",
          ],
        },
        "For example: 3 hours were approved, but it was 2. The correction is an entry of minus 1 hour. If the 3 hours were already billed, the next billing export holds the minus hour at the same rate.",
        {
          list: [
            "A correction that was not submitted can be deleted. The approved time then counts as before.",
            "If you were wrong twice, correct the original entry again, not the correction.",
            "Leads and managers can correct time on their projects too. Their correction goes to approval at once, and you cannot take it back for them.",
          ],
        },
      ],
    },
    {
      id: "leaving",
      title: "When someone leaves",
      body: [
        "When a person leaves the organization, their running timer stops and is saved. Everything they had not submitted goes to the approvers. No hours are lost.",
      ],
    },
  ],
};
