import type { DocPage } from "../words.ts";

export const notifications: DocPage = {
  slug: "notifications",
  title: "Notifications",
  glyph: "notifications",
  about: "What Stratum tells you, where it tells you, and how to hear less or more.",
  sections: [
    {
      id: "read",
      title: "Read your notifications",
      body: [
        "**Notifications** in the menu lists what concerns you, with the newest first. What you have not read is marked **New**.",
        {
          list: [
            "Press what a notification is about to open it. That also marks it as read.",
            "**Mark as read** does it without opening anything.",
            "**Mark all as read** does it for all of them. For what is read, no email or phone notification comes any more.",
            "Choose **Unread** under **Show** to see only what is new.",
          ],
        },
        "You are never told of what you did yourself, nor of anything you may not open. When several similar things happen within five minutes, they become one notification. Notifications are kept for 90 days.",
      ],
    },
    {
      id: "what",
      title: "What you are told",
      body: [
        {
          table: {
            head: ["What happened", "Who hears of it", "At first"],
            rows: [
              [
                "Someone gives you a task",
                "The new owner and those who are added to help",
                "App, email, phone",
              ],
              ["Someone mentions you", "Whoever is named, alone or in a team", "App, email, phone"],
              [
                "Someone comments on your work, or in a thread you are in",
                "Those who wrote in the thread, and the people on the task, whoever added the file, or the leads and managers of the project",
                "App",
              ],
              [
                "Time is sent for your approval, or yours is decided on",
                "Leads and managers, and then the person whose time it is",
                "App, email, phone",
              ],
              [
                "The client answers, or it is the client's turn",
                "The clients when they are asked. Leads and managers when a client answers",
                "App, email, phone",
              ],
              [
                "Your task is due, late, or its due date moves",
                "The people on the task",
                "App, email, phone",
              ],
              ["The status of your task changes", "The people on the task", "App"],
              [
                "A budget you look after reaches a warning level",
                "Leads and managers",
                "App, email, phone",
              ],
            ],
          },
        },
        "**At first** is what is ticked before you change anything.",
        "Reminders come at 8 in the morning: for what is due tomorrow, and for what became late the day before.",
      ],
    },
    {
      id: "choose",
      title: "Choose what you hear of",
      body: [
        {
          steps: [
            "Open **Notifications** and choose **Notification settings**.",
            "Under **What you hear of**, tick **In the app**, **Email** or **Phone** for each kind, in any combination.",
          ],
        },
        "Each tick is saved at once. If you belong to several organizations, each has its own settings.",
      ],
    },
    {
      id: "projects",
      title: "One project different from the others",
      who: "Everyone except clients",
      body: [
        "Under **Projects that differ**, pick a project at **Choose for a project**. It begins with what you chose for all projects. Then change what should be different, for example only mentions in a project you only follow.",
        "**Same as all projects** forgets that choice again. You can do this for up to 200 projects.",
      ],
    },
    {
      id: "email",
      title: "By email",
      body: [
        "An email waits five minutes. What you have read in the app by then is left out, and what came together is in one email. The email says what happened and where, but never repeats the text of a comment.",
        "To get less, tick **One email a day, with everything in it** and choose a time under **Send it at**. Then press **Save times**. Your phone is not changed by this.",
      ],
    },
    {
      id: "phone",
      title: "On the phone",
      body: [
        "Sign in to the Stratum app on your phone, and allow notifications when it asks. They arrive within seconds. When more than three come at once, they become one.",
        "They show names and titles, never the text of a comment. If nothing arrives, look in the settings of the app. They say whether your phone shows notifications from Stratum.",
      ],
    },
    {
      id: "quiet",
      title: "Quiet hours",
      body: [
        {
          steps: [
            "In **Notification settings**, go to **When email and phone notifications come**.",
            "Tick **Quiet hours**, and set **From** and **Until**. They may go past midnight.",
            "Check the **Time zone**. It was taken from the first browser you used, and also decides when reminders come.",
            "Press **Save times**.",
          ],
        },
        "During quiet hours email and phone wait. What has come together arrives when they are over. In the app everything still appears at once. The daily email comes at its own time, even within quiet hours.",
      ],
    },
    {
      id: "clients",
      title: "For clients",
      body: [
        "Clients hear of three things: that something waits for them or for their approval, that the team writes to them, and that someone mentions them. They get these in the app, by email and on the phone, and can change it in the same settings.",
      ],
    },
  ],
};
