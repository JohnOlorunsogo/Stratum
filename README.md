<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/banner-dark.webp">
  <img src=".github/assets/banner-light.webp" alt="Stratum. Know where every client project stands. Plan, time, budget and client approval, kept in one record instead of four tools." width="100%">
</picture>

<p align="center">
  <a href="https://github.com/JohnOlorunsogo/Stratum/actions/workflows/check.yaml"><img src="https://github.com/JohnOlorunsogo/Stratum/actions/workflows/check.yaml/badge.svg?branch=main" alt="Checks on main"></a>
</p>

<p align="center">
  <a href="#what-you-get">What you get</a> ·
  <a href="#built-to-be-trusted">Built to be trusted</a> ·
  <a href="#run-it">Run it</a> ·
  <a href="#how-it-is-built">How it is built</a> ·
  <a href="#run-it-for-others">Host it</a>
</p>

Stratum is for firms that deliver projects for clients: agencies, consultancies, engineering and design studios. Most of them plan in one tool, write hours in another, watch the budget in a spreadsheet, and look for the client's yes somewhere in their email. By the time the four agree, it is too late to do anything about it.

In Stratum they are layers of the same project. Someone logs an hour, and the budget moves. A task slips, and the plan says by how many days. The client approves a design, and it is on record who said yes, to which version, and when.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/dashboard-dark.webp">
  <img src=".github/assets/dashboard-light.webp" alt="The dashboard. One of three projects needs a look: 76% of its budget is used and 55% of its tasks are done." width="100%">
</picture>

## What you get

### A plan that admits when it slips

Tasks as a list, a board, a calendar or a Gantt chart, with dependencies, milestones, working days and public holidays. The plan you started with stays as a thin line under every bar, so nobody can quietly move the goalposts. Before you save a change, you see everything it pushes back.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/gantt-dark.webp">
  <img src=".github/assets/gantt-light.webp" alt="A Gantt chart that reads: ends January 19, 4 days later than planned. The first plan is drawn under each bar." width="100%">
</picture>

### Clients who can answer for themselves

Clients get a page of their own, showing only what you chose to share. They approve a milestone or one exact version of a file, or say what should change, and every round is kept. They work from a computer or a phone, and they never take up a paid place.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/client-dark.webp">
  <img src=".github/assets/client-light.webp" alt="The client's page on a computer, and on a phone where a homepage design waits for approval." width="100%">
</picture>

### Hours that turn into a bill

<table>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/time-dark.webp">
        <img src=".github/assets/time-light.webp" alt="A week of hours, waiting for approval.">
      </picture>
      <p><b>Time.</b> Start a timer or write it down later. People submit their week, and whoever leads the project approves it or sends it back with a reason.</p>
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/budget-dark.webp">
        <img src=".github/assets/budget-light.webp" alt="A project budget, 76% used, with warnings set at 80% and 100%.">
      </picture>
      <p><b>Budget.</b> Rates by person, job role, client or project. Warnings come before the money runs out. Approved hours are exported for billing once, and only once.</p>
    </td>
  </tr>
</table>

### And the rest of the working day

- **159 ready-made plans** in 27 fields of work, from a new website to opening a clinic. Or save your best project as a template
- **Live for everyone.** What a colleague changes appears on your screen while you look at it
- **Comments and files** where the work is, with versions, previews and a virus check. You always see whether the client reads along
- **A phone app** for iOS and Android, for tasks, time, approvals and clients
- **An API** for everything people do with projects, with keys that can never do more than the person who made them
- **Easy to come and go.** Import tasks from a spreadsheet, and export everything you have at any time
- **A guide inside the app**, searchable, and open at the page that fits what you are looking at
- **Light and dark**, usable by keyboard alone, and checked for accessibility on every change

## Built to be trusted

Client work is confidential, so one firm must never see a trace of another. That is not left to careful programming:

| Promise                       | What keeps it                                                                                                                                         |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| Firms are kept apart          | PostgreSQL row security is forced on every table that holds a firm's data. A new endpoint without a test for access from another firm fails the build |
| You learn nothing by guessing | What you may not see answers as if it did not exist                                                                                                   |
| Changes are not lost          | A change and the news of it are saved together or not at all, and tests kill real processes to prove it                                               |
| Two people can edit at once   | Nobody overwrites a colleague without being shown both versions                                                                                       |
| History cannot be rewritten   | Each audit record is sealed with the one before it, and the chain is checked every day                                                                |
| Accounts are hard to steal    | Passkeys, or a password that always needs a second factor. Single sign-on with OpenID Connect and SAML                                                |

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/) and Node 24 with corepack.

```bash
make setup   # install dependencies, start the stack, migrate, seed
make dev     # run Core, Background, Realtime and the web app
```

Then open <http://localhost:55173> and create an account. Every email the local stack sends arrives at <http://localhost:58025>.

To look around with sample data instead, sign in as `ada@northwind.test` with the password in `services/core/src/core/seed.py` and the code that `make code` prints. The guide is at <http://localhost:55173/docs>, and the API is described at <http://localhost:55173/api>.

<details>
<summary><b>Sign-in with Google and Microsoft, and the ports</b></summary>
<br>

Sign-in with Google and Microsoft appears once their client ids and secrets are in `services/core/.env`; see `.env.example` there.

The local stack uses ports in the 5xxxx range, so it does not collide with a Postgres or Redis you already run.

</details>

<details>
<summary><b>The phone app</b></summary>
<br>

Needs Xcode for iOS, or Android Studio with its own JDK as `JAVA_HOME`. With `make dev` running:

```bash
cd apps/mobile
npx expo prebuild   # make the ios and android projects from app.config.ts
pnpm ios            # or: pnpm android, after adb reverse tcp:55173 tcp:55173
```

It signs in through the web app. `STRATUM_URL` names another server when the app is built. Pushes need the keys described in `services/core/.env.example`, and a real phone.

</details>

## How it is built

```mermaid
flowchart LR
  web["Web app<br>React"] --> core
  phone["Phone app<br>React Native"] --> core
  programs["Your programs"] --> core
  core["Core API<br>Python, FastAPI"] --> db[("PostgreSQL")]
  db --> background["Background<br>events and jobs"]
  background --> valkey[("Valkey")]
  valkey --> realtime["Realtime<br>TypeScript, WebSocket"]
  realtime -. "live changes" .-> web
```

| Where                     | What                                                                                                                                                                                                                    |
| ------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `services/core`           | The product, in eight modules: identity, work, time and budget, collaboration, files, notifications, platform, AI. Each owns its own database schema and role, and the build refuses a module that reaches into another |
| `services/realtime`       | Carries changes to open screens. Keeps no lasting data                                                                                                                                                                  |
| `apps/web`, `apps/mobile` | What people use, on the web and on the phone                                                                                                                                                                            |
| `apps/operator`           | The console for whoever runs the platform, with a server and a database role of its own                                                                                                                                 |
| `packages`                | The design system, the generated API client, and the rules that web and phone share                                                                                                                                     |
| `infra`                   | The local stack, and everything to host it                                                                                                                                                                              |

```bash
make check      # formatting, types and unit tests
make journeys   # whole stories in a real browser, needs make dev
make faults     # kills real processes and looks for anything lost
```

## Run it for others

[`infra/hosted`](infra/hosted/README.md) puts everything on one Linux server, with HTTPS, alarms, backups elsewhere and new versions without a pause. [Its runbook](infra/hosted/RUNBOOK.md) says what to do when an alarm goes off. `infra/hosted/try/try.sh up` tries it on your own computer, and `infra/hosted/try/drill.py` loses that server on purpose and brings it back.

- Core refuses to start outside local use without its own `CORE_SECRET_KEYS`
- Core counts sign-in attempts by address. Behind a proxy, `FORWARDED_ALLOW_IPS` must name that proxy, and Core refuses to start without it
- `make operator do="add you@example.test Your Name"` prints a link that sets up a key for the operator console, at http://localhost:55175. `make operator` lists the other commands

---

<sub>The studio, the museum and the people in the pictures are made up.</sub>
