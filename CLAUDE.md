# Delivery platform

Read `docs/plan.md` for the current phase and `docs/blueprint/blueprint.md` for product rules. The blueprint wins on product behaviour; `docs/decisions/` wins on architecture.

## Layout

- `services/core`: Python, FastAPI. Two entry points: the API and Background (relay, event readers, jobs)
- `services/realtime`: TypeScript, WebSocket fan-out only. Holds no lasting data
- `apps/web`: React. `packages/ui`: design system. `packages/api-client`: generated, never edited by hand
- `infra/compose`: local stack

## Module rules (the build enforces these)

- Modules in Core: identity, work, time_budget, collaboration, file, notification, platform. Shared code is in `kit`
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

## Commits

Single-line Conventional Commits under 72 characters. No body, no trailers.
