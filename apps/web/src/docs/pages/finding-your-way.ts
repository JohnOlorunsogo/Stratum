import type { DocPage } from "../words.ts";

export const findingYourWay: DocPage = {
  slug: "finding-your-way",
  title: "Finding your way",
  glyph: "search",
  about: "The menu, the search, the keyboard, and the small signs you meet on every screen.",
  sections: [
    {
      id: "menu",
      title: "The menu",
      body: [
        "The menu on the left is the same on every screen of an organization. It shows only places you may open, so a colleague's menu can be longer or shorter than yours.",
        {
          terms: [
            [
              "Work",
              "**My Work**, **Search**, **Notifications**, **All projects**, **Clients**, **Teams** and **Templates**. Owners and administrators find their [Dashboard](dashboard) above them.",
            ],
            [
              "Time",
              "**My time**, **Approvals** and **Billing**. Owners and administrators also find **Rates** here.",
            ],
            [
              "Your projects",
              "The projects you belong to. The one you have open is always listed, even when it is not one of yours.",
            ],
            [
              "Organization",
              "**API keys** and **Your organizations** for everyone. **People**, **Settings**, **Plan** and **Audit log** for those whose role includes them.",
            ],
          ],
        },
        "At the foot of the menu are the running timer, files on their way up, your account, the light or dark look, and the way out.",
        {
          note: "If you belong to several organizations, their names are in a list at the top of the menu. Choose another one there to switch.",
        },
      ],
    },
    {
      id: "search",
      title: "Searching",
      body: [
        "**Search** looks through the names and descriptions of projects and tasks, and through comments. Press `⌘K` on a Mac, or `Ctrl K` elsewhere, to go there from any screen.",
        {
          list: [
            "Type at least two letters. Every word you type has to be there, and the last one may be unfinished.",
            "Capitals and accents make no difference.",
            "A task number such as `WEB-12` finds that task.",
            "You only ever find what you may open.",
          ],
        },
        "To narrow the tasks of a single project, use [its filters](views#filters) instead.",
      ],
    },
    {
      id: "tips",
      title: "Tips on the screen",
      body: [
        "Rest the pointer on a button, a tab or a place in the menu for a moment, and a short tip says what it does. Reaching it with the `Tab` key shows the tip at once. `Escape` closes it.",
        "A small question mark beside a field explains what the field means or changes. Rest the pointer on it, or tap it on a touch screen.",
        "**Documentation** at the foot of the menu opens the page about the screen you are on, in a new tab.",
      ],
    },
    {
      id: "live",
      title: "Live screens",
      body: [
        "An open project changes by itself when somebody else changes it. **Live** beside its name says that the connection is up.",
        "When the connection is lost, the same place says that Stratum is reconnecting. Until it is back, the screen loads again every 30 seconds.",
      ],
    },
    {
      id: "keyboard",
      title: "By keyboard",
      body: [
        "Everything in Stratum works without a mouse.",
        {
          table: {
            head: ["Key", "What it does"],
            rows: [
              ["`Tab` and `Shift Tab`", "To the next control, or back to the one before"],
              ["`Enter` or `Space`", "Presses a button. `Enter` follows a link"],
              ["Arrow keys", "Move inside a list, a table, a menu or a row of tabs"],
              ["`Escape`", "Closes a tip, a menu or a dialog, and empties a search box"],
              ["`⌘K` or `Ctrl K`", "Opens the search"],
            ],
          },
        },
        "The first stop of the `Tab` key on each screen is **Skip to content**, which jumps past the menu.",
      ],
    },
    {
      id: "look",
      title: "Light and dark",
      body: [
        "The button at the foot of the menu changes between light and dark in this browser. To follow the device again, choose **Same as this device** under **Appearance** on [your account page](your-account).",
        "Stratum also follows your device when it asks for less motion, less transparency or more contrast.",
      ],
    },
  ],
};
