import type { DocPage } from "../words.ts";

export const statusDraft: DocPage = {
  slug: "status-draft",
  title: "Draft a status with AI",
  glyph: "edit",
  about: "Let AI put together what changed, check it against its sources, and post it as your own.",
  sections: [
    {
      id: "ask",
      title: "Ask for a draft",
      who: "Leads of the project",
      body: [
        "This needs [AI to be switched on](ai#on) in your organization, with a model that works. Otherwise there is no button for it.",
        {
          steps: [
            "Open **Overview** and go to **How it is going**.",
            "Press **Draft with AI**. It can take up to two minutes. You may go elsewhere meanwhile, the draft waits for you here.",
            "Read the draft, and what each sentence rests on.",
            "Press **Use this text**. It goes into **Why**, below anything you wrote there already.",
            "Change it, choose how the project is under **The project is**, and press **Post update**.",
          ],
        },
        "A draft says when it was made, and does not change with the project after that. What you write under **Why** stays while you look something up elsewhere, until you post it, sign out or close the tab.",
        "**Stop** ends it while it works. Nothing is posted before you press **Post update**.",
      ],
    },
    {
      id: "from",
      title: "What it is made from",
      body: [
        "It looks at what happened since the last status. If there is none yet, it looks at the whole project:",
        {
          list: [
            "Tasks that were finished, and how many were added.",
            "Tasks that are late, and dates that moved.",
            "What waits for the client.",
            "The milestones that come next.",
            "How much of the budget is used, if you may see it.",
          ],
        },
        "It takes up to ten of each. [What is sent, and where](ai#sent) says what goes to the model and what never does.",
      ],
    },
    {
      id: "check",
      title: "Check it",
      body: [
        "Below each sentence is what it rests on. Follow a source to see for yourself. Stratum puts in the names, numbers and dates itself and drops drafts that say something without a source. That catches much, but not a sentence that gives the wrong impression.",
        {
          careful:
            "AI knows only what is in Stratum. It does not know what was said on the phone or what worries you. Ask yourself what the draft leaves out.",
        },
        {
          note: "If the draft speaks of the budget, remember that everyone who can open the project reads a status, also those who cannot see the budget.",
        },
        "A sentence is left out when what it rests on was deleted or you can no longer open it.",
      ],
    },
    {
      id: "no-thanks",
      title: "Do without it",
      body: [
        "Press **No thanks**. You can say why, and only that reason is kept. The draft is gone.",
        "A status that began as a draft says **Drafted with AI** once it is posted, for everyone who reads it. If you empty **Why** and write your own words, it does not.",
      ],
    },
    {
      id: "problems",
      title: "When there is no draft",
      body: [
        {
          terms: [
            [
              "There was nothing new to report",
              "Nothing worth a sentence had happened since the last status. That is an answer too. If something has changed since, **Close** it and ask again.",
            ],
            [
              "No good draft this time",
              "The model tried up to three times, and our checks found something wrong each time. You see what was gathered, to write it yourself.",
            ],
            [
              "The monthly limit is used up",
              "An administrator can [raise it](ai#limit), or it goes on next month.",
            ],
            [
              "The model could not be reached",
              "Try again in some minutes. If it stays that way, tell an administrator.",
            ],
          ],
        },
      ],
    },
  ],
};
