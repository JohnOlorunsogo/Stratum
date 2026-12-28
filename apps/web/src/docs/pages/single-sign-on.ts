import type { DocPage } from "../words.ts";

export const singleSignOn: DocPage = {
  slug: "single-sign-on",
  title: "Single sign-on",
  glyph: "link",
  about: "Let members sign in with the account your company gave them.",
  sections: [
    {
      id: "what",
      title: "What it does",
      body: [
        "Members sign in to Stratum with their company account, from a system such as Okta, Entra ID or Google Workspace. When you close that account, the person can no longer come in this way.",
        "Stratum speaks **OpenID Connect** and, where it is offered, **SAML**. The settings show the choice between them only where both can be used.",
        "It comes with the trial and with the Business and Enterprise [plans](plan).",
        {
          note: "Whoever runs the connected system decides who gets in here. That is why only owners can connect or change it. Administrators see whether it is connected.",
        },
      ],
    },
    {
      id: "before",
      title: "Before you begin",
      who: "Owners",
      body: [
        {
          list: [
            "[Prove your email domain](organization-settings#domains). Only accounts with an address at a proven domain count.",
            "Have someone at hand who may add an application in your company's sign-in system.",
            "Keep your own passkey or password. Owners never come in through single sign-on, so a fault over there cannot lock everyone out.",
          ],
        },
      ],
    },
    {
      id: "openid",
      title: "Set up OpenID Connect",
      who: "Owners",
      body: [
        {
          steps: [
            "Open **Settings** and go to **Single sign-on**. If there is a choice under **It works with**, choose **OpenID Connect**.",
            "In your sign-in system, make a web application that signs in with OpenID Connect.",
            "Copy the address shown at **Redirect** into it.",
            "Copy its **Issuer address**, **Client ID** and **Client secret** into Stratum. The secret is kept encrypted.",
            "Choose **Save**, then **Try it** and sign in over there yourself.",
          ],
        },
        "Until trying it has worked once, nobody else can use it. Afterwards the settings show when it was tried and as whom.",
        {
          note: "With Google, only company accounts of Google Workspace count, not private ones.",
        },
      ],
    },
    {
      id: "saml",
      title: "Set up SAML",
      who: "Owners",
      body: [
        {
          steps: [
            "Under **It works with**, choose **SAML**.",
            "In your sign-in system, make a SAML application. Give it **our metadata**, or copy the two values shown at **Answers go to (ACS URL)** and **Audience (entity ID)**.",
            "Have it send each person's email, first name and last name.",
            "Put the address of its metadata, or the XML itself, under **Its metadata**.",
            "Choose **Save**, then **Try it** and sign in over there yourself.",
          ],
        },
        "An address is read once, when you save. When the certificate over there changes, load the metadata again under **Change system**. Stratum warns you 30 days before the certificate you gave it ends.",
      ],
    },
    {
      id: "choices",
      title: "Who comes in, and who has to",
      who: "Owners",
      body: [
        "Two choices appear once trying it has worked:",
        {
          terms: [
            [
              "New people become members",
              "Someone at one of your domains who comes in for the first time becomes a member by themselves, as long as your plan has room. Without this, they are told to ask for an invitation. Someone with an open invitation always gets the role it names.",
            ],
            [
              "Members must sign in this way",
              "Members and administrators can open the organization only through your system. Their own passkey or password still opens the rest of their account.",
            ],
          ],
        },
        "Owners always sign in their own way. Clients are not affected and keep theirs.",
        {
          note: "Someone you removed does not come back through single sign-on. Invite them if you want them back.",
        },
      ],
    },
    {
      id: "signing-in",
      title: "How people sign in with it",
      body: [
        {
          steps: [
            "Choose **Sign in through your company** on the sign-in page.",
            "Enter your work email and choose **Continue**.",
            "Sign in on the page of your company. You come back to Stratum by yourself.",
          ],
        },
        "If you are signed in already and an organization asks for this, choose **Continue through** with its name.",
        "Coming in this way opens that one organization. To open the rest of your account, see [Signing in through your company](your-account#company).",
      ],
    },
    {
      id: "how-long",
      title: "How long it lasts",
      body: [
        "After someone came in through your system, the organization stays open to them for 7 days in that browser. If you set **Sign in again after** in the [security rules](organization-settings#security-rules), that time counts instead.",
        "The rule that everyone signs in with two factors does not ask people who came in this way for more. Your own system sees to that.",
        "If members must sign in this way, an API key works only while the person who made it has come in through your system within the last 30 days.",
      ],
    },
    {
      id: "change",
      title: "Change or remove it",
      who: "Owners",
      body: [
        {
          terms: [
            [
              "New secret or certificate",
              "Choose **Change system** and enter it for the same system. Nothing else changes, and people stay signed in.",
            ],
            [
              "Another system",
              "It has to be tried again before others can use it. Until then members sign in their own way, also if they had to use the old one. API keys that were made after coming in this way end.",
            ],
            [
              "Remove",
              "Members sign in their own way again. Whoever only ever came in through your system is asked to set up a passkey or password by a link to their email. API keys made after coming in this way end.",
            ],
          ],
        },
        "All owners get an email each time something about it changes, and the [audit log](audit-log) records it.",
        "If your plan no longer includes single sign-on, what you set up keeps working. You can then only loosen its rules or remove it.",
      ],
    },
    {
      id: "problems",
      title: "When it does not work",
      body: [
        {
          table: {
            head: ["What it says", "What to do"],
            rows: [
              [
                "You are not a member there yet",
                "Ask an administrator for an invitation, or an owner to let new people become members by themselves.",
              ],
              [
                "The account has no address at a domain of the organization",
                "Use your work account, or prove the domain it belongs to.",
              ],
              [
                "Another account there was used for this person before",
                "Sign in your own way first, then come in through your organization once.",
              ],
              [
                "The answer was meant for another application",
                "In your sign-in system, set the audience, also called entity ID, to the one shown in the settings.",
              ],
              ["The answer had run out", "Check that the clock of your sign-in system is right."],
              [
                "The answer was not signed with the certificate we know",
                "Load the metadata again under **Change system**.",
              ],
              ["The organization is full", "Make room, or choose a plan for more people."],
            ],
          },
        },
      ],
    },
  ],
};
