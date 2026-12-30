# Stratum

Read `docs/plan.md` for the current phase and `docs/blueprint/blueprint.md` for product rules. The blueprint wins on product behaviour; `docs/decisions/` wins on architecture. `docs/` is not in Git: it exists only on the owner's machine, so never commit it or quote it in tracked files.

## Layout

- `services/core`: Python, FastAPI. Three entry points: the API, Background (relay, event readers, jobs) and the AI worker, which alone may call models
- `services/realtime`: TypeScript, WebSocket fan-out only. Holds no lasting data
- `apps/web`: React. `packages/ui`: design system. `packages/api-client`: generated, never edited by hand
- `apps/operator`: the console for those who run the platform. Its server is `core.console`, a program of its own with a database role of its own; the public API never routes to it
- `apps/mobile`: React Native with Expo. `packages/shared`: words, dates and rules that web and phone share
- `infra/compose`: local stack

## Module rules (the build enforces these)

- Modules in Core: identity, work, time_budget, collaboration, file, notification, platform, ai. Shared code is in `kit`
- Each module owns one PostgreSQL schema and one role. Never query another module's tables
- A module may import another module only through its `public.py`
- No foreign key crosses a schema. Store the other module's id as a plain uuid
- Every tenant table has `org_id`, row security enabled AND forced, and `org_id` first in its main indexes

## Request rules

- All database work goes through `kit.db.transaction(...)`, which sets the module role and `app.org_id`
- A change and its event are written in the same transaction with `kit.events.emit`
- Every endpoint makes a permission check through `kit.authz`. No access returns 404. Only someone who can already see the record gets 403
- `PATCH` needs `If-Match`; `POST` accepts `Idempotency-Key`; errors are RFC 9457
- Every new endpoint needs an entry in the cross-tenant suite, or the build fails
- Events carry ids and changed field names, never comment text or file names

## Data rules

- UUIDv7 ids, money in minor units plus currency, durations in seconds, moments in UTC, due dates as plain dates

## Interface rules

- The look is glass strata: a pale lit canvas, translucent panes, white raised cards, one cobalt accent. Use the tokens in `packages/ui/src/styles.css`, never raw colors
- Blur is for what floats over other content (menus, dialogs, bars that stay). Never on rows, cards, columns or the rail
- Artwork, icons and the core come from `@stratum/ui/art`. The four materials always mean the same: cobalt the plan, ice time, sea the budget, amber the client's approval
- Controls come from `@stratum/ui`, built on React Aria. Do not hand-roll one
- Color never carries meaning alone. Every screen passes the axe checks in both themes and works by keyboard
- Motion uses `--quick`, `--calm`, `--slow` and `--settle` on transform and opacity only, never fades page text, and stops under `prefers-reduced-motion`

## Commands

`make dev` runs everything. `make check` before each commit; `make journeys` (needs `make dev`) and `make faults` before finishing a phase. After changing an endpoint or event run `make generate`. `make code` prints the sign-in code for the sample people; local mail arrives at http://localhost:58025; `make operator` runs operator commands

## Commits

Single-line Conventional Commits under 72 characters. No body, no trailers.
