import type { DocPage } from "../words.ts";

export const clientPortal: DocPage = {
  slug: "client-portal",
  title: "For clients: your portal",
  glyph: "overview",
  about: "For you, if a company you work with invited you to follow a project in Stratum.",
  sections: [
    {
      id: "what",
      title: "What this is",
      body: [
        "A company that works for you uses Stratum to run your project. We call them the team. They gave you a page of your own, where you can see how the project is going, open files, answer questions and write to them.",
        "It costs you nothing. You see what the team shares with you, and nothing else of theirs. If others from your side were invited too, they see the same as you.",
      ],
    },
    {
      id: "first-time",
      title: "Signing in for the first time",
      body: [
        {
          steps: [
            "Open the email that invites you to the project, and press **Open the project**. The link works for 7 days.",
            "Write **Your name**. The team sees it beside your answers and messages.",
            "Press **Create a passkey**. You then sign in with your fingerprint, your face or the PIN of your device, and have no password to remember.",
            "Or choose **Use a password instead**. You then also need an authenticator app on your phone, which shows a new code every 30 seconds.",
            "If you are shown recovery codes, keep them in a safe place. Each of them lets you in once if you lose your device.",
          ],
        },
        "If you already have an account in Stratum, sign in with it, then press **Join** beside the name of the company.",
        {
          note: "The invitation is for the address it was sent to. If the link has expired, ask the team to send it again.",
        },
      ],
    },
    {
      id: "come-back",
      title: "Coming back later",
      body: [
        "Open the link in any email from Stratum, or the sign-in page, and sign in the same way as before.",
        "If you cannot, press **Can’t sign in?** on that page and write your email address. You get a link. You also need a code from your authenticator app, or one of your recovery codes. If you have neither, ask the team: an administrator there can reset how you sign in.",
      ],
    },
    {
      id: "projects",
      title: "Your projects",
      body: [
        "After signing in you see **Your projects**, with how many things wait for you in each. If there is only one project, it opens at once.",
        "The menu also has your **Notifications**. If more than one company invited you, choose between them under **Your organizations**.",
      ],
    },
    {
      id: "page",
      title: "What is on the page of a project",
      body: [
        {
          terms: [
            [
              "Waiting for you",
              "What the team needs from you: something to approve, or a step where it is your turn. If there is nothing, it says so.",
            ],
            [
              "Plan",
              "The steps the team shares with you, with their dates and how many are done. Each is **Planned**, **Under way** or **Done**. A milestone is an important point in the project.",
            ],
            ["Files", "Documents, pictures and other files for you."],
            [
              "Decisions",
              "What you or others from your side have answered. It is there once something was decided.",
            ],
            ["Messages", "What you and the team write to each other about the project."],
          ],
        },
        "Press the name of a step or a file to open it. **All of** and the name of the project brings you back.",
      ],
    },
    {
      id: "your-turn",
      title: "When it is your turn",
      body: [
        "Sometimes the team needs something from you before they can go on, such as a text or a decision. The step is then under **Waiting for you**, often with a note that says what they need.",
        "Open it and answer with a message. The team marks the step as finished, so it can stay on your list for a while after you answered.",
      ],
    },
    {
      id: "approve",
      title: "Answering a request for approval",
      body: [
        "The team can ask you to approve a milestone or a file. You get an email, and the request is under **Waiting for you**.",
        {
          steps: [
            "Press the request to open it. Read the note, and look at the file if there is one.",
            "If all is well, press **Approve**. You are asked once more before it counts.",
            "If not, press **Ask for changes**, write what should change, and press **Send to the team**.",
          ],
        },
        "Not sure yet? Write a message below and ask. The request stays open.",
        {
          careful:
            "Your answer is for everyone on your side, and you cannot take it back. The first of you to answer decides. If you made a mistake, write to the team. They can ask you again.",
        },
        "Your name, your answer and the time are recorded, and both sides can look them up later. If a request is gone before you answered, the team took it back or somebody on your side was faster.",
      ],
    },
    {
      id: "files",
      title: "Looking at files",
      body: [
        "Press the name of a file to see it. Many files have a preview, of up to 20 pages. For the whole file, press the **Download** button below it.",
        "You see the version that the team shared with you last. If they ask you to approve a certain version, that is the one you see.",
        {
          note: "You cannot add files yourself. Ask the team how they would like to receive them.",
        },
      ],
    },
    {
      id: "messages",
      title: "Writing to the team",
      body: [
        {
          steps: [
            "Go to **Messages**, on the project, or on the step or file it is about.",
            "Press **Write a message**, or **Reply** below a message.",
            "Write it and press **Send**.",
          ],
        },
        "Everyone who works on the project can read it, and so can the others on your side. You can **Edit** or **Delete** your own messages later.",
        { careful: "The words of a deleted message are gone for good." },
      ],
    },
    {
      id: "notifications",
      title: "Emails and notifications",
      body: [
        "You hear from Stratum when something waits for you, when the team writes to you, and when someone mentions you. You get an email, and a notification under **Notifications**. If you use the Stratum app, your phone tells you too.",
        "An email waits five minutes, and leaves out what you have read by then.",
        "To change this, open **Notifications** and then **Notification settings**. You can turn off what you do not need, get one email a day, or set quiet hours.",
      ],
    },
    {
      id: "closed",
      title: "When you can only read",
      body: [
        "When the project is finished, the team can close it. You can still read everything, but no longer answer or write.",
        "The page can also say that nothing can be changed for now. That is about the team's account with Stratum, not about you. Ask them if you need something.",
        "If a project or a file is gone, the team no longer shares it with you. Ask them if you did not expect that.",
      ],
    },
  ],
};
