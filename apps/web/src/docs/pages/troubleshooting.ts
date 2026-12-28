import type { DocPage } from "../words.ts";

export const troubleshooting: DocPage = {
  slug: "troubleshooting",
  title: "When something goes wrong",
  glyph: "warning",
  about: "What the messages mean, and what to try before you ask someone.",
  sections: [
    {
      id: "cannot-sign-in",
      title: "I cannot sign in",
      body: [
        {
          terms: [
            [
              "I lost my phone",
              "Choose **Can’t sign in?** on the sign-in page. You need the email we send you and one of your recovery codes.",
            ],
            [
              "I have no recovery codes left",
              "An administrator of your organization can reset how you sign in. Ask them.",
            ],
            [
              "No email arrives",
              "Wait a minute and look in the spam folder. For your safety the page does not say whether the address has an account, so check it for a typing error too.",
            ],
            [
              "The link no longer works",
              "Links run out, and most can be used once. Ask for a new one.",
            ],
            [
              "“There is already an account for that email”",
              "You have signed up in another way before. Sign in that way, then add Google or Microsoft on your account page.",
            ],
            [
              "“Too many attempts”",
              "Wait a little, then try again. This slows down anyone who guesses.",
            ],
          ],
        },
      ],
    },
    {
      id: "organization-closed",
      title: "An organization does not open",
      body: [
        {
          table: {
            head: ["What you read", "What it means"],
            rows: [
              [
                "It asks for two factors",
                "Its administrators want everyone to use a passkey or an authenticator app. Add one on that page",
              ],
              [
                "Sign in through your organization",
                "It uses its own sign-in system. Follow the button there",
              ],
              [
                "Confirm it is you",
                "It asks for a fresh sign-in, because the last one was too long ago",
              ],
              [
                "Almost there",
                "Some new organizations are checked by hand first. It opens after that",
              ],
              [
                "Closed to you for now",
                "Your sign-in was reset by another organization. An administrator here has to let you back in",
              ],
              ["Closed for now", "Nothing is deleted. Its owners got an email about why"],
            ],
          },
        },
      ],
    },
    {
      id: "nothing-here",
      title: "“Nothing here”",
      body: [
        "The page was removed, or you have no access to it. Stratum gives the same answer to both on purpose, so that nobody can find out what exists by trying. If a colleague sent you the link, ask them to add you to the project.",
      ],
    },
    {
      id: "missing-button",
      title: "A button or a tab is missing",
      body: [
        "Stratum shows only what you may use. A viewer has no **Add task**, and only those who run a project see its budget. [Who can do what](roles) says which role you need. The project lead can change your role in a project, an administrator your role in the organization.",
      ],
    },
    {
      id: "not-saved",
      title: "“Someone else changed this first”",
      body: [
        "A colleague saved the same thing a moment before you. What you typed is still on your screen. Look at what they changed, then save once more to put yours on top.",
      ],
    },
    {
      id: "reconnecting",
      title: "“Reconnecting”",
      body: [
        "The live connection is lost, often because a laptop slept or a network changed. The screen still refreshes every 30 seconds, and it returns to **Live** by itself. If it never does, a company network may block the kind of connection it needs, called WebSocket. Your IT department can allow it for the address of Stratum.",
      ],
    },
    {
      id: "server",
      title: "“The server did not answer”",
      body: [
        "Check your own connection first, then try again. What you saved before is safe, and trying again does not make a second copy.",
      ],
    },
    {
      id: "file-waits",
      title: "A file does not open",
      body: [
        {
          terms: [
            [
              "Being checked for viruses",
              "This usually takes moments, longer for large files. It opens by itself after that.",
            ],
            [
              "Blocked",
              "A virus was found in it, it is a program, or it is packed too deeply to be checked. Nobody can open it. The file says which it was.",
            ],
            [
              "The upload stopped",
              "Choose the same file again in the same place within 7 days. It goes on with what is missing.",
            ],
            ["No preview", "Not every kind of file can be shown. Download it to open it."],
          ],
        },
      ],
    },
    {
      id: "read-only",
      title: "Nothing can be changed",
      body: [
        "A bar above every page says that the plan has ended. Everything can still be read and exported. An owner can choose a plan, and work goes on from where it was. See [Your plan](plan).",
        "If only one project cannot be changed, it is probably archived. The page of that project says so.",
      ],
    },
    {
      id: "deleted",
      title: "I deleted something by mistake",
      body: [
        "Deleted tasks wait in the **Trash** tab of their project for 30 days, and deleted projects at the foot of **All projects**. A change to many tasks at once can be undone from the list of tasks.",
        "Is something gone for good? Say so quickly, with the time it was last there. Whoever runs your Stratum may be able to bring it back from a backup.",
      ],
    },
    {
      id: "asking",
      title: "Asking for help",
      body: [
        "Tell support what you did, what you expected, what happened instead, and the time. Never send passwords, codes or API keys. If support has to look at your organization, an owner allows it for a limited time under **Settings**.",
      ],
    },
  ],
};
