import type { DocPage } from "../words.ts";

export const yourAccount: DocPage = {
  slug: "your-account",
  title: "Your account",
  glyph: "account",
  about: "Signing up, ways to sign in, getting back in, your devices, your picture and your data.",
  sections: [
    {
      id: "sign-up",
      title: "Create an account",
      body: [
        "You have one account, with one email address, for every organization you belong to. If a colleague or a company invited you, open the link in that email instead: it leads through the same steps and lets you in at the end.",
        {
          steps: [
            "Choose **Create an account** on the sign-in page.",
            "Enter your email address and choose **Email me a link**. The link works once, for 24 hours.",
            "Open the link. Under **Set up your account**, enter your name.",
            "Choose **Create a passkey**. Or enter a password and choose **Use a password instead**, then connect an authenticator app.",
            "Save the recovery codes you are shown, tick **I have saved these codes** and choose **Continue**.",
          ],
        },
        "If there is already an account for the address, the email says so, and you can sign in or get back in.",
        "A new account joins by itself every organization that lets people with its email domain in without asking. Others that you may join are listed under **Your organizations**.",
      ],
    },
    {
      id: "ways",
      title: "Ways to sign in",
      body: [
        "Your account page lists every way you have, under **Ways to sign in**. Keep at least two, so that losing one device does not lock you out.",
        {
          table: {
            head: ["Way", "How it works", "Two factors"],
            rows: [
              ["Passkey", "Your fingerprint, face or device PIN. You can have several", "Yes"],
              [
                "Password",
                "At least 15 characters, always together with a code from your authenticator app",
                "Yes",
              ],
              [
                "Google or Microsoft",
                "You sign in on their page. The buttons are there only where this is turned on",
                "No, it counts as one",
              ],
              [
                "Through your company",
                "Your organization's own sign-in system, see [Single sign-on](single-sign-on)",
                "That system sees to it",
              ],
            ],
          },
        },
        "To change a way to sign in, you must have signed in within the last 10 minutes. If it was longer ago, **Confirm it is you** opens first.",
        {
          list: [
            "The only way you have to sign in cannot be removed. Add another one first.",
            "An authenticator app is not a way to sign in by itself. It belongs to your password, and stays as long as you have one.",
            "We send you an email each time a way to sign in is added or removed.",
          ],
        },
      ],
    },
    {
      id: "passkeys",
      title: "Passkeys",
      body: [
        "A passkey is kept by your device or your password manager. There is nothing to remember, and it works only on the real site, so nobody can trick you into giving it away.",
        {
          steps: [
            "Open your account and go to **Ways to sign in**.",
            "Choose **Add a passkey**.",
            "Follow what your browser or device asks.",
          ],
        },
        "Add one for each device that does not share its passkeys with another. To sign in, choose **Use a passkey**.",
      ],
    },
    {
      id: "passwords",
      title: "Passwords and the authenticator app",
      body: [
        "A password needs at least 15 characters. Four unrelated words work well. Passwords that are easy to guess are refused.",
        "A password always works together with an app that shows a new code every 30 seconds. So connect the app first, and the button for the password appears after that.",
        {
          steps: [
            "Choose **Add an authenticator app** and scan the code with the app, or type the key into it.",
            "Enter the six digits it shows under **Code from the app** and choose **Check code**.",
            "Choose **Add a password** and enter one.",
          ],
        },
        {
          list: [
            "**Replace authenticator app** connects another one. The codes of the old one stop working.",
            "**Change password** signs out all your other devices.",
            "Each code works once. After several wrong ones you have to wait, and we send you an email.",
          ],
        },
      ],
    },
    {
      id: "recovery-codes",
      title: "Recovery codes",
      body: [
        "You get ten codes when you first set up a passkey or an authenticator app. Each one works once, in place of a code from your app or as proof when you have lost your device. Spaces, dashes and capitals do not matter.",
        "Your account page shows how many are unused and warns you when fewer than three are left. **Make new codes** gives you ten new ones.",
        { careful: "The codes you had stop working as soon as you make new ones." },
        "Keep them where you can reach them without your device: printed, or in a password manager that you also have elsewhere. If you sign in only with Google or Microsoft you have no codes. Your way back is then with them.",
      ],
    },
    {
      id: "lost-access",
      title: "If you cannot sign in",
      body: [
        {
          steps: [
            "Choose **Can’t sign in?** on the sign-in page.",
            "Enter your email address and choose **Email me a link**. This link works for one hour.",
            "Open it, and enter a code from your authenticator app or one of your recovery codes.",
            "Set up a new way to sign in and save the new recovery codes.",
          ],
        },
        {
          careful:
            "Doing this ends all your sessions and all your API keys, and replaces your recovery codes.",
        },
        "If you have neither the app nor a code, ask an owner or administrator of your organization to [reset your sign-in](people-and-teams#reset). For your safety, other organizations you belong to stay closed until someone there lets you back in.",
      ],
    },
    {
      id: "company",
      title: "Signing in through your company",
      body: [
        "If your organization has its own sign-in system, choose **Sign in through your company** and enter your work email.",
        "Coming in this way opens your work in that organization. The rest of your account, such as your name and your other organizations, stays closed until you show in a way of your own that it is you. **Open the rest** on your account page does that. If you never had a way of your own, **Email me a link** lets you set one up.",
      ],
    },
    {
      id: "devices",
      title: "Your devices",
      body: [
        "**Where you are signed in** lists each browser and phone, with its network address and when it was last used. **End** signs one out. **End all others** signs out everything but the device you are on.",
        "A session lasts at most 30 days. An organization can ask you to sign in sooner than that. We send you an email when someone signs in from a device we do not know.",
        {
          note: "If you see a device you do not recognize, end it, then change your password or remove the way to sign in that you no longer trust.",
        },
      ],
    },
    {
      id: "name-and-picture",
      title: "Name, picture and look",
      body: [
        {
          terms: [
            [
              "Name",
              "Shown beside your work, to colleagues and to clients. Change it and choose **Save name**. Web addresses are not allowed in it.",
            ],
            [
              "Picture",
              "**Add a picture** takes a JPEG, PNG or WebP and uses the middle of it. Colleagues see it, and so do clients you write to. **Remove picture** brings back your initials.",
            ],
            [
              "Theme",
              "**Same as this device**, **Light** or **Dark**. It counts only for this browser.",
            ],
          ],
        },
        "Your email address cannot be changed on this page.",
      ],
    },
    {
      id: "time-off",
      title: "Time off",
      body: [
        "Under **Time off**, choose the **First day off** and the **Last day off**, then **Add time off**. Leave the last day empty for a single day.",
        "[Planning](planning) keeps these days free of your work. Colleagues see only that dates move, not why. Time off belongs to one organization, so with several you choose which one first. An owner or administrator can also enter it for you.",
      ],
    },
    {
      id: "phone",
      title: "The app on your phone",
      body: [
        {
          steps: [
            "Open the app and choose **Sign in**. Your phone's browser opens.",
            "Sign in there as you always do.",
            "Check the address that is shown and choose **Continue in the app**. **Use another account** lets you sign in as someone else.",
          ],
        },
        {
          careful:
            "Continue only if you started this in the app yourself. Whoever sent you such a page would otherwise be signed in as you.",
        },
        "An organization with its own sign-in system opens on the phone only after that sign-in. The page offers it when it is needed. The phone appears under **Where you are signed in**, where you can end its session.",
      ],
    },
    {
      id: "organizations",
      title: "Several organizations",
      body: [
        "**Your organizations** in the menu shows where you belong and what waits for you.",
        {
          terms: [
            [
              "Waiting for you",
              "Invitations, and organizations that people with your email domain may join. **Join** opens one at once. With **Ask to join**, an administrator decides and you get an email.",
            ],
            ["Where you belong", "Choose a name to open it. **Leave** ends your access at once."],
            [
              "Start a new one",
              "Enter a name and choose **Create organization**. You become its owner. Some new organizations are checked by a person before they open.",
            ],
          ],
        },
        {
          careful:
            "After you leave an organization, only a new invitation brings you back. Your open tasks there have no owner any more. The only owner cannot leave: [hand over ownership](people-and-teams#ownership) first.",
        },
      ],
    },
    {
      id: "your-data",
      title: "Your data and leaving for good",
      body: [
        "**Download a copy** gives you a file with your details and what you wrote and entered in each organization. An organization that asks for more proof before it opens is only named in it.",
        "**Delete your account** shows what will happen and asks you to type your email address.",
        {
          list: [
            "Your name, your ways to sign in and your settings are deleted.",
            "What you did stays with the organizations you did it for, under the name Former member.",
            "Your open tasks lose their owner.",
          ],
        },
        {
          careful:
            "This cannot be undone. While you are the only owner of an organization it is refused, and you are told which one.",
        },
      ],
    },
  ],
};
