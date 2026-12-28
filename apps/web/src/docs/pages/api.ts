import type { DocPage } from "../words.ts";

export const api: DocPage = {
  slug: "api",
  title: "Programs and the API",
  glyph: "external",
  about: "Let a program read and change your work, with a key that can never do more than you.",
  sections: [
    {
      id: "start",
      title: "What you can do with it",
      body: [
        "The API lets your own programs do what you do on screen: add tasks from another system, read hours for a report, or keep two lists the same. [The API page](/api) lists every request, what to send and what you get back. This page explains what holds for all of them.",
        "The same list for machines is an OpenAPI description at `/v1/openapi.json`. Many tools can make a client from it.",
      ],
    },
    {
      id: "keys",
      title: "Make a key",
      who: "Everyone except clients",
      body: [
        {
          steps: [
            "Choose **API keys** in the menu.",
            "Enter a **Name** that says what it is for, such as Nightly report.",
            "Under **It can**, choose **Read** or **Read and change**.",
            "Under **It works for**, choose 30 days, 90 days or 1 year.",
            "Choose **Make key**, then **Copy**. Put the key in a safe place and choose **I have kept it**.",
          ],
        },
        {
          careful:
            "The key is shown once. Whoever has it can work here as you, so never put it in a page, a shared file or a message.",
        },
        "You can have 20 keys in each organization. Their time cannot be made longer: make a new key before the old one runs out. **End** stops a key at once. Owners and administrators see the keys of everyone and can end them. You get an email whenever a key is made in your name.",
      ],
    },
    {
      id: "what-a-key-may",
      title: "What a key may do",
      body: [
        "A key works as the person who made it, in one organization. It can never do more than that person can at that moment. If you lose a project, your keys lose it too. When you are removed, or your sign-in is reset, your keys end.",
        "Some things are for people only and answer `403` with the code `not_with_a_key`: signing in, who belongs to the organization, the plan, keys, single sign-on, support, closing, and the export of everything.",
        "If your organization requires [single sign-on](single-sign-on#how-long), a key works only while you have come in that way within the last 30 days.",
      ],
    },
    {
      id: "first-request",
      title: "A first request",
      body: [
        "Send the key with every request, in the `Authorization` header. The ids are in the address of any page: `/o/ORGANIZATION/p/PROJECT`.",
        {
          code: `curl https://YOUR_STRATUM/v1/orgs/ORGANIZATION/tasks \\
  -H "Authorization: Bearer stm_YOUR_KEY" \\
  -H "Content-Type: application/json" \\
  -H "Idempotency-Key: import-row-17" \\
  -d '{"project_id": "PROJECT", "title": "Measure the site"}'`,
        },
        "Put the address you use for Stratum in place of `YOUR_STRATUM`. The [API page](/api) shows this example with your address filled in.",
      ],
    },
    {
      id: "values",
      title: "How values are written",
      body: [
        {
          table: {
            head: ["Kind", "Written as", "Example"],
            rows: [
              ["Moment", "UTC", "`2030-05-14T09:30:00Z`"],
              ["Due date", "A plain date, without a time", "`2030-05-14`"],
              ["Duration", "Seconds", "`5400` is an hour and a half"],
              [
                "Money",
                "The smallest unit of the currency, with the currency beside it",
                "`12550` is 125.50 in euros",
              ],
            ],
          },
        },
        "A field that the API does not know is refused, so a typing mistake never passes unseen.",
      ],
    },
    {
      id: "versions",
      title: "Changing something safely",
      body: [
        "Every record has a `version`. Send the one you read with each `PATCH`, in the `If-Match` header:",
        { code: `If-Match: "3"` },
        {
          terms: [
            [
              "`412` with `version_conflict`",
              "Someone changed it after you read it. The answer holds the record as it is now under `current`. Look at it, then try again with its version.",
            ],
            ["`428` with `version_required`", "The header is missing."],
          ],
        },
        "That way two programs, or a program and a person, never undo each other's work without noticing.",
      ],
    },
    {
      id: "repeating",
      title: "Sending again without doing it twice",
      body: [
        "When an answer gets lost, you cannot know whether the request arrived. Give each `POST` an `Idempotency-Key` of 8 to 200 characters that belongs to that one thing, such as the number of a row you import. Within 24 hours the same request with the same key is done once, and you get the first answer again, with the header `Idempotent-Replay: true`.",
        "The same key with a different request answers `422` with `idempotency_key_reused`.",
      ],
    },
    {
      id: "paging",
      title: "Long lists",
      body: [
        "Lists come in pages. Each answer has `items` and `next_cursor`. Send that value as `cursor` in the next request, until it is null. `limit` sets how many come at once, from 1 to 200. Without it you get 50.",
      ],
    },
    {
      id: "limits",
      title: "Limits",
      body: [
        {
          list: [
            "600 requests a minute for each key.",
            "3,000 requests a minute for the whole organization.",
            "60 a minute for each person for requests that touch very many records at once.",
          ],
        },
        "Each answer says where you stand, in `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`. Over the limit you get `429`, and `Retry-After` says how many seconds to wait.",
      ],
    },
    {
      id: "errors",
      title: "When something is refused",
      body: [
        "Errors come as `application/problem+json`. Let your program go by `code`, which stays the same. Show `title` to people.",
        {
          table: {
            head: ["Status", "What it means"],
            rows: [
              [
                "`401`",
                "The key is missing, wrong, ended or too old. The code is `unknown_key` for a key we do not know.",
              ],
              [
                "`402`",
                "The [plan](plan#read-only) has ended, does not include this, or has no room left.",
              ],
              [
                "`403`",
                "You can see it but may not do this. The code is `read_only_key` when a key that can only read tries to change something.",
              ],
              [
                "`404`",
                "It is not there, or you may not know about it. The answer is the same, see [Why it says that something is not there](roles#not-found).",
              ],
              [
                "`409`",
                "It does not fit how things are now, such as a change in an archived project.",
              ],
              ["`412`", "Someone changed it first."],
              ["`422`", "Something in what you sent is not right."],
              ["`429`", "Too many requests. Wait as long as `Retry-After` says."],
            ],
          },
        },
      ],
    },
  ],
};
