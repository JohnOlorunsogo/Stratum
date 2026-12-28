import type { DocPage } from "../words.ts";

export const howItWorks: DocPage = {
  slug: "how-it-works",
  title: "How the system works",
  glyph: "baseline",
  about: "What happens between pressing a button and a colleague seeing it, in plain words.",
  sections: [
    {
      id: "parts",
      title: "The parts",
      body: [
        "Stratum is a small number of programs, each with one task.",
        {
          table: {
            head: ["Part", "What it does"],
            rows: [
              ["The web app", "Every screen you see in a browser"],
              ["The phone app", "The same work on iPhone and Android"],
              [
                "Core",
                "Answers every request. It checks who you are and what you may do, applies the rules and saves",
              ],
              [
                "Background",
                "Does what nobody should wait for: notices, emails, reminders, virus checks, previews, exports and cleaning up",
              ],
              ["Realtime", "Tells open screens that something changed. It keeps nothing itself"],
              ["The database", "Holds everything except the contents of files"],
              ["File storage", "Holds the files. Browsers send files to it directly"],
              ["Access control", "Knows who has which role on what, and answers Core's questions"],
              ["Virus scanner", "Looks at every file before anyone can open it"],
              ["Preview maker", "Turns office documents into pages that a browser can show"],
            ],
          },
        },
        "Core itself is divided into seven areas: people and organizations, work, time and budget, comments and approvals, files, notices, and the running of the platform. Each area has its own part of the database and cannot read the tables of another.",
      ],
    },
    {
      id: "a-change",
      title: "How a change travels",
      body: [
        "Say you move a task to **Done**.",
        {
          steps: [
            "Your browser sends the change to Core, with the version of the task you were looking at.",
            "Core checks your session, your role in the project and that version.",
            "The new status and a short record of the change are saved together. Either both are kept or neither is, so nothing changes without a trace.",
            "Background puts these records in one fixed order and passes them on.",
            "Realtime tells every open screen of that project what changed. The screens then ask Core for the new state, and each gets only what its own person may see.",
            "Background also writes notices for those concerned, adds to the activity of the project and, where it matters, to the audit log.",
          ],
        },
        "The records that travel hold ids and the names of the fields that changed. They never hold the text of a comment or the name of a file.",
      ],
    },
    {
      id: "same-time",
      title: "When two people change the same thing",
      body: [
        "Everything that can be changed has a version, which goes up by one with every change. If you save something that a colleague changed a moment before, Stratum does not overwrite their work in silence. It tells you that someone else changed it first, and what you typed stays on your screen.",
        "Pressing a button twice, or losing the connection in the middle, does not make two of something either. Each attempt to create something carries a mark, and the same mark is acted on only once.",
      ],
    },
    {
      id: "live",
      title: "How screens stay up to date",
      body: [
        "Realtime numbers the changes of each project. When a screen notices that a number is missing, it loads the project again. Nobody works from an old picture without knowing.",
        "When the connection is lost, the screen says so, loads again every 30 seconds, and goes back to live updates by itself.",
      ],
    },
    {
      id: "apart",
      title: "How organizations are kept apart",
      body: [
        "Many organizations share one system, so this is checked several times over.",
        {
          list: [
            "Every record carries the organization it belongs to.",
            "Each piece of work on the database is tied to one organization. The database itself refuses to show or change rows of another, even if a program were to ask for them.",
            "Every request is checked against your role before anything is read.",
            "What you may not see is answered as if it did not exist, so nobody can find out by trying addresses.",
            "Automatic tests try to reach the data of one organization from another at every address the system has. A new address without such a test cannot be released.",
          ],
        },
      ],
    },
    {
      id: "files",
      title: "What happens to a file",
      body: [
        {
          steps: [
            "Your browser sends the file in parts, directly to the file storage. If the connection drops, it goes on with the parts that are missing. An unfinished upload is kept for 7 days.",
            "The file is checked for viruses. Until that is done, nobody can open it. If the scanner is not available, files wait. None is let through unchecked.",
            "Pictures, PDFs and office documents get a preview, so they can be looked at without opening the file.",
            "Each time a file is opened or downloaded, Core checks your access first and then hands out a link that works for a short time.",
          ],
        },
        "Programs, such as `.exe` or `.app` files, are refused. More under [Files](files).",
      ],
    },
    {
      id: "values",
      title: "Dates, times and money",
      body: [
        {
          terms: [
            [
              "Moments",
              "When something happened is stored in universal time and shown in the time of your device.",
            ],
            [
              "Due dates",
              "Plain calendar dates without a time zone. The 3rd of March is the 3rd of March for everyone.",
            ],
            ["Durations", "Kept in seconds, so nothing is lost to rounding on the way."],
            [
              "Money",
              "Kept in the smallest unit of its currency, such as cents, always together with that currency.",
            ],
          ],
        },
      ],
    },
    {
      id: "when-parts-fail",
      title: "When a part fails",
      body: [
        "The parts are separate so that one can fail without taking the rest with it.",
        {
          table: {
            head: ["What is down", "What you notice"],
            rows: [
              ["Realtime", "Screens refresh every 30 seconds instead of at once"],
              [
                "Background",
                "Notices, emails, live updates and virus checks wait, then catch up in the right order",
              ],
              ["The virus scanner", "New files stay closed until they are checked"],
              ["The preview maker", "Files have no preview. They can still be downloaded"],
              [
                "Access control",
                "What you had open can be read for up to a minute. Changes are refused rather than guessed at",
              ],
              ["The database", "Stratum cannot be used until it is back. What was saved is safe"],
            ],
          },
        },
      ],
    },
    {
      id: "limits",
      title: "Limits that keep it fast",
      body: [
        {
          list: [
            "Each person, and each API key, may send 600 requests a minute. An organization may send 3,000. Normal work stays far below that.",
            "Requests that read or change thousands of records at once are limited to 60 a minute.",
            "At most 200 tasks can be changed in one go, and 5,000 tasks imported from one file.",
          ],
        },
        "Past a limit you are asked to wait for a moment. Nothing is lost.",
      ],
    },
  ],
};
