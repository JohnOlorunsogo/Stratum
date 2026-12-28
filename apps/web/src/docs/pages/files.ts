import type { DocPage } from "../words.ts";

export const files: DocPage = {
  slug: "files",
  title: "Files",
  glyph: "files",
  about: "Keep the files of a project in one place, with every version, checked for viruses.",
  sections: [
    {
      id: "library",
      title: "The files of a project",
      body: [
        "The **Files** tab holds everything added to a project or to one of its tasks. The file changed last is first. **Find a file** looks for part of a name.",
        "Press a name to open the page of the file, with its preview, its versions and its comments. **Download** saves it without opening the page.",
        "Everyone who can open the project can open its files. Clients see only the versions shared with them.",
      ],
    },
    {
      id: "add",
      title: "Add files",
      who: "Leads, managers and contributors",
      body: [
        {
          steps: [
            "Open the **Files** tab, or a task if the file belongs to it.",
            "Press **Add files** and choose one or more, or drop them on the page.",
            "Go on working. The upload continues while you are on other pages of Stratum.",
          ],
        },
        "A file added to a task is listed with the task and in the library of the project.",
        {
          note: "A folder cannot be added. Add the files in it, or put them in a ZIP file.",
        },
      ],
    },
    {
      id: "uploads",
      title: "Files on their way",
      body: [
        "**Uploads**, at the foot of the menu, shows each file on its way. Three are sent at once, and the others wait their turn.",
        {
          terms: [
            [
              "Go on",
              "The connection was lost. It continues with what is missing. What was sent is kept.",
            ],
            [
              "Choose file",
              "The page was reloaded in the middle of it. Choose the same, unchanged file, and only the rest is sent.",
            ],
            ["Cancel", "Stops the upload and erases what was sent."],
          ],
        },
        "Your browser warns you before you close the tab while something is being sent. An unfinished upload is kept for 7 days.",
      ],
    },
    {
      id: "check",
      title: "The virus check",
      body: [
        "Every version of every file is checked before anyone can open it. Until then it says **Being checked for viruses**. This is usually a matter of moments, and longer for large files.",
        "A file is blocked, and its content erased, for one of these reasons:",
        {
          list: [
            "A virus was found in it.",
            "It is a program, by its name or by what is in it. Inside a ZIP file programs are allowed, and are checked with it.",
            "It is packed too deeply to be checked.",
            "Its content was lost on the way. Upload it again.",
          ],
        },
        {
          note: "Two kinds can be opened with a remark beside them: files with a password, which the check could not look into, and very large files, which are checked in parts.",
        },
      ],
    },
    {
      id: "preview",
      title: "Look at a file",
      body: [
        "The page of a file shows a preview, so that you can look at it without downloading it.",
        {
          table: {
            head: ["Kind", "With a preview"],
            rows: [
              ["Pictures", "PNG, JPEG, GIF, WebP, AVIF, BMP and TIFF"],
              ["Documents", "PDF, Word, OpenDocument and RTF"],
              ["Tables", "Excel and OpenDocument"],
              ["Slides", "PowerPoint and OpenDocument"],
            ],
          },
        },
        "Files over 100 MB have no preview, and of a long document the first 20 pages are shown. A file without a preview can still be downloaded.",
      ],
    },
    {
      id: "versions",
      title: "Versions",
      who: "Leads, managers and contributors add versions",
      body: [
        "When a file has changed, do not add it as a new one. Open its page and press **Add a version**. The comments, the task and the link to the file stay the same.",
        {
          list: [
            "Every earlier version is kept, with who added it and when. A file can have up to 500.",
            "**Show** puts an older version in the preview, and **Download** saves that one.",
            "The file takes the name of the new version once it is checked. While the check runs, the version before it can be opened.",
            "Clients do not see a new version until you share it.",
          ],
        },
      ],
    },
    {
      id: "share",
      title: "Share a file with the client",
      who: "Leads and managers, on a project with a client",
      body: [
        "Each version has its own **Share with client**. Every client on the project can then open exactly this version, and it is marked **Client sees this**. **Stop sharing** closes it to them again. What they have downloaded stays with them.",
        "**Ask for approval** goes further:",
        {
          steps: [
            "Press **Ask for approval** beside the version.",
            "Write a **Note to the client** if the name does not say enough, and choose a day under **Answer wanted by** if there is one.",
            "Send it. The version becomes visible to every client on the project, and they get an email.",
          ],
        },
        "The first client to answer decides. More under [Clients](clients).",
      ],
    },
    {
      id: "change",
      title: "Rename a file or give it to a task",
      who: "The person who added it, and leads and managers",
      body: [
        "**Change** on the page of the file opens its **Name** and **With task**. Choose **No task** to keep it with the project only. Earlier versions keep the names they came with.",
        "When a task moves to another project, its files move with it, and are no longer shared with the client.",
      ],
    },
    {
      id: "talk",
      title: "Comments on a file",
      body: [
        "Each file has its own **Comments**, for what concerns the file and not the task. They work as they do everywhere. See [Comments and activity](comments).",
      ],
    },
    {
      id: "delete",
      title: "Delete a file",
      who: "The person who added it, and leads and managers",
      body: [
        "**Delete** on the page of the file removes it with all its versions.",
        {
          careful: "A deleted file is gone at once. It is not kept in the trash.",
        },
        {
          list: [
            "If somebody else has added a version, only leads and managers can delete the file.",
            "A file that a client has approved or declined cannot be deleted. It is part of what was agreed.",
          ],
        },
      ],
    },
    {
      id: "limits",
      title: "Size and room",
      body: [
        {
          list: [
            "One file can have up to 5 GB.",
            "An empty file cannot be added.",
            "One person can have up to 100 unfinished uploads.",
          ],
        },
        "How much room there is for all files together depends on [your plan](plan). All versions count, and so do uploads on their way. To make room, delete files that nobody needs.",
      ],
    },
  ],
};
