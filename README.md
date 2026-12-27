# Stratum

Plan, time, budget and client approval for firms that deliver projects for clients.

## Run it

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 24 with corepack.

```bash
make setup   # install dependencies, start the stack, migrate, seed
make dev     # run Core, Background, Realtime and the web app
make check   # what the pipeline runs, apart from journeys and faults
```

Then open <http://localhost:55173>. You can create an account of your own: every email the local stack sends arrives at <http://localhost:58025>. To use the sample data instead, sign in as `ada@northwind.test` with the password in `services/core/src/core/seed.py` and the code that `make code` prints.

Sign-in with Google and Microsoft appears once their client ids and secrets are in `services/core/.env`; see `.env.example` there.

## The phone app

Needs Xcode for iOS, or Android Studio with its own JDK as `JAVA_HOME`. With `make dev` running:

```bash
cd apps/mobile
npx expo prebuild   # make the ios and android projects from app.config.ts
pnpm ios            # or: pnpm android, after adb reverse tcp:55173 tcp:55173
```

It signs in through the web app. `STRATUM_URL` names another server when the app is built. Pushes need the keys described in `services/core/.env.example`, and a real phone.

## Run it for others

[`infra/hosted`](infra/hosted/README.md) puts everything on one Linux server, with HTTPS, alarms, backups elsewhere and new versions without a pause. [Its runbook](infra/hosted/RUNBOOK.md) says what to do when an alarm goes off. `infra/hosted/try/try.sh up` tries it on your own computer, and `infra/hosted/try/drill.py` loses that server on purpose and brings it back.

- Core refuses to start outside local use without its own `CORE_SECRET_KEYS`
- Core counts sign-in attempts by address. Behind a proxy, `FORWARDED_ALLOW_IPS` must name that proxy, and Core refuses to start without it
- `make operator do="add you@example.test Your Name"` prints a link that sets up a key for the operator console, at http://localhost:55175. `make operator` lists the other commands

The local stack uses ports in the 5xxxx range so it does not collide with a Postgres or Redis you already run.
