import type { DocPage } from "../words.ts";

export const ai: DocPage = {
  slug: "ai",
  title: "AI for your organization",
  glyph: "setup",
  about: "Switching AI on or off, connecting a model of your own, limits, and what is sent where.",
  sections: [
    {
      id: "what",
      title: "What it does",
      body: [
        "AI in Stratum drafts texts from what is in a project. So far that is one thing: a [draft of a status](status-draft). It never posts, sends or changes anything. A person reads the draft, changes it, and decides.",
        "It works with a model of your own: from a provider where you have an account, or on a computer that whoever runs your Stratum has set up. Stratum has no model of its own and sells none.",
        "It is off until an owner or administrator switches it on. While it is off, no screen speaks of it, apart from the settings.",
        {
          note: "If there is no **AI** under **Settings**, it is not open to your organization yet. Which plans include it is under [Your plan](plan).",
        },
      ],
    },
    {
      id: "on",
      title: "Switch it on and connect a model",
      who: "Owners and administrators",
      body: [
        {
          steps: [
            "Open **Settings**, go to **AI** and choose **Settings of AI**.",
            "Turn on **AI** and confirm it.",
            "Under **Models**, choose **Where it runs**. For a provider that is not listed, choose **Another provider** and enter its address.",
            "Enter the **Name of the model** exactly as the provider writes it, and a **Key**.",
            "Choose **Connect model**. It is tested at once, which can take some minutes.",
          ],
        },
        "The first model you connect does the work. Connect another and choose **Use this one** to change over.",
        {
          note: "Make a key for Stratum alone, and set at the provider how much it may spend. Then you can end that one key without touching anything else.",
        },
      ],
    },
    {
      id: "test",
      title: "What the test says",
      who: "Owners and administrators",
      body: [
        "Models differ in what they can do. Stratum gives each one small tasks with made-up texts, and shows what it is good for:",
        {
          terms: [
            [
              "Cannot do enough",
              "Nobody gets a draft while this is the chosen model. The page says what went wrong.",
            ],
            ["For drafts and summaries", "Enough for a draft of a status."],
            ["For everything but pictures", "It can also look things up by itself."],
            ["For everything", "It can read pictures too."],
          ],
        },
        "Every night the test runs again, because providers change their models. **Test again** does it now. Tests use tokens of your account and count toward the monthly limit.",
      ],
    },
    {
      id: "sent",
      title: "What is sent, and where",
      body: [
        "Something is sent only when a person asks for a draft, and only from the project they ask about. It goes to the model you chose and nowhere else. The page names that place.",
        {
          table: {
            head: ["What", "Sent"],
            rows: [
              ["Name and dates of the project, and its last status", "Yes"],
              [
                "Titles and dates of tasks that were finished, moved, are late, come next or wait for the client",
                "Yes",
              ],
              ["Names of files the client was asked to approve", "Yes"],
              ["How much of the budget is used", "Only if the person who asks may see the budget"],
              ["Who did or missed something", "No"],
              ["Comments, and what is in files", "No"],
              ["Hours of people, and rates", "No"],
            ],
          },
        },
        {
          careful:
            "A title or a status is sent as it was written. If someone wrote a name into it, the name goes along. What the provider keeps, and for how long, is in your agreement with them.",
        },
        "A model on a computer in the network of your server is reached without encryption there. The page says so next to it.",
      ],
    },
    {
      id: "limit",
      title: "The monthly limit",
      who: "Owners and administrators",
      body: [
        "Models count in tokens, pieces of about four letters. Under **Limit and use** you see what this month has used, and what earlier months used for which purpose. It is never counted by person.",
        "Change **Tokens a month at most** and choose **Save limit**. When the limit is reached, AI rests until the next month begins or you raise it. Months are counted by UTC.",
      ],
    },
    {
      id: "off",
      title: "Switch it off",
      who: "Owners and administrators",
      body: [
        "Turn off **AI** and confirm it. It counts for everyone at once. What is under way stops within a minute, and drafts that nobody has used yet are gone.",
        {
          list: [
            "Statuses that people posted stay. If one began as a draft by AI, it still says so.",
            "Models stay connected, but nothing is sent to them. Choose **Remove** to delete a model with its key.",
            "The limit and the counts of tokens stay.",
          ],
        },
      ],
    },
    {
      id: "kept",
      title: "What is kept",
      who: "Owners and administrators",
      body: [
        "What was sent, answered and drafted is deleted after 30 days. Until then only the person who asked can open it. A draft that they refuse goes at once. Under **What AI kept**, **Delete it now** removes all of it for everyone.",
        "A key is kept encrypted, and nobody can see it again, not even you. The [audit log](audit-log) records each change to these settings.",
      ],
    },
    {
      id: "problems",
      title: "When a model does not work",
      who: "Owners and administrators",
      body: [
        "The page says what the last test ran into. The usual reasons:",
        {
          table: {
            head: ["What is wrong", "What to do"],
            rows: [
              [
                "The key is refused",
                "Make a new key at the provider, connect the model again with it, and remove the old one.",
              ],
              [
                "The model is not known",
                "Compare its name with the provider's list, letter by letter.",
              ],
              ["No credit is left", "Add credit at the provider, then choose **Test again**."],
              [
                "It cannot be reached",
                "Check the address. For a computer of your own, ask whoever runs your Stratum.",
              ],
              [
                "It cannot do enough",
                "Connect a larger model. If it runs on a computer of your own and forgets the beginning of a text, raise its context length first.",
              ],
            ],
          },
        },
        "The **context length** is how much a model can read at once. Programs that run models on a computer of your own often set it far lower than the model allows. It has to be 16,000 tokens or more for drafts, and 64,000 or more for the rest of the test. More takes more memory and time, so go no higher than the computer can carry. Then choose **Test again**.",
      ],
    },
  ],
};
