import type { DocPage } from "../words.ts";

export const security: DocPage = {
  slug: "security",
  title: "Security and your data",
  glyph: "api-keys",
  about: "How accounts and data are protected, what is kept about people, and for how long.",
  sections: [
    {
      id: "signing-in",
      title: "Signing in",
      body: [
        {
          list: [
            "A password never opens an account by itself. It always needs a code from an authenticator app as well.",
            "A passkey is stronger still: it cannot be typed into a false page, because it works only at the real address.",
            "Passwords have at least 15 characters, and those that are easy to guess are refused. Only a hash is kept, from which the password cannot be read.",
            "Attempts are counted, so guessing is slow.",
            "When you sign in from a browser we have not seen, you get an email about it.",
            "The sign-in and recovery pages never say whether an address has an account.",
          ],
        },
        "Setting all this up is explained under [Your account](your-account). An organization can ask for more, such as two factors for everyone or [single sign-on](single-sign-on).",
      ],
    },
    {
      id: "sessions",
      title: "Sessions",
      body: [
        "Once you are in, your browser holds a session. It lasts at most 30 days, and an organization can make it shorter for its people. Your account page lists where you are signed in and lets you end each session.",
        "Delicate changes, such as adding a way to sign in or closing an organization, ask you to show again that it is you if you last did so more than 10 minutes ago.",
        "The keys to your session travel in cookies that no script on the page can read. If a stolen one is ever used a second time, the whole session ends.",
      ],
    },
    {
      id: "access",
      title: "Access",
      body: [
        "Everyone sees only what their roles allow. What is outside them looks as if it did not exist, in the screens, in the search and for programs alike. The complete tables are under [Who can do what](roles).",
        "Clients are kept to their own portal. They see what your team shares with them and nothing of how you work: no internal comments, hours, rates or budgets.",
        "When somebody is removed, their access ends at once. Pages they still have open close within a minute.",
      ],
    },
    {
      id: "files",
      title: "Files",
      body: [
        "Every version of a file is checked for viruses before anyone can open it, and programs are refused. Files are served from an address of their own, apart from the app, so nothing inside a file can act in your name. Links to files work for a short time only.",
      ],
    },
    {
      id: "audit",
      title: "The audit log",
      body: [
        "Changes to access, settings and money are written to a log that nobody can edit, with who did it, when and from which device. Each entry is sealed with the one before it, so a change made anywhere, even in the database itself, would show. Those with the auditor extra read it under [Audit log](audit-log).",
      ],
    },
    {
      id: "support",
      title: "What support can see",
      body: [
        "Support cannot look at what is in your organization unless an owner allows it. The owner opens the door for at most 24 hours. Owners and administrators can close it earlier. That it was opened, and each time support looked, is in your audit log. See [Organization settings](organization-settings).",
      ],
    },
    {
      id: "kept",
      title: "What is kept, and for how long",
      body: [
        {
          table: {
            head: ["What", "How long"],
            rows: [
              ["Projects, tasks, comments, files, hours", "As long as the organization has them"],
              [
                "Deleted tasks and projects",
                "30 days in the trash, then gone for good. Approved time and expenses are kept",
              ],
              ["Unfinished uploads", "7 days"],
              ["Your account", "Until you delete it"],
              ["Past sessions, with device and network address", "90 days"],
              ["Emails we sent", "14 days"],
              ["Notices", "90 days"],
              ["Exports of everything", "7 days, or until removed"],
              ["Audit log", "As long as the organization, and at least a year after it closes"],
              [
                "A closed organization",
                "30 days, in which an owner can take it back. Then all is deleted",
              ],
            ],
          },
        },
        {
          note: "In the server setup that comes with Stratum, backups are encrypted before they leave the server and kept for 35 days. What you delete is gone from the last of them within 43 days.",
        },
      ],
    },
    {
      id: "yours",
      title: "Taking your data with you",
      body: [
        "Owners and administrators can export everything the organization has as one ZIP file: every table, for people as CSV and for programs as JSON, and every file. This works even after a plan has ended. Single projects, billing lines and the audit log have exports of their own.",
        "When you delete your account, your name on past work becomes “Former member”. One thing stays as it was signed: the name under a client's approval, because it is the proof of what was agreed.",
      ],
    },
  ],
};
