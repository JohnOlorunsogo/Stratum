# Personal data, field by field

What Stratum keeps about people, why, and until when. `tests/test_personal_data.py` compares this
with the database: a new field about a person fails the build until it is here.

**How long** uses these words:

- **Account:** until the person deletes their account. Their name becomes "Former member" then.
- **Organization:** as long as the organization has it, at most until 30 days after it closes. What a
  person did there stays when they leave, without their name once their account is deleted.
- Backups are kept for 35 days, and what is deleted there for 7 more, so that an intruder cannot
  destroy them. What is deleted here is gone from them within 43.

Whoever runs Stratum is the processor for everything marked **Organization**, and the controller for
the rest.

## Who someone is, and signing in

| Table | Fields | Purpose | How long |
| --- | --- | --- | --- |
| identity.user_account | id, email, name, locale, time_zone | To sign in, be recognized by colleagues, and see one's own time | Account |
| identity.picture | user_id, image, changed_at | A picture that the person may add. Colleagues see it, and clients they write to. Drawn anew, so nothing hidden in the file is kept | Until they remove it, or Account |
| identity.credential | user_id, name, external_id, last_used_at | Passkeys, password, code app and accounts elsewhere. Secrets are hashed or encrypted | Account |
| identity.recovery_code | user_id, used_at | To get back in. Only hashes | Account |
| identity.session | user_id, device, ip, phone, started_at, refreshed_at | To show where someone is signed in, and end it | 90 days |
| identity.device | user_id, seen_at | To tell a known browser from a new one, and warn about new ones | 400 days after last use |
| identity.flow | user_id, data | Half-finished sign-ups and resets | 1 day after they run out |
| identity.push_address | user_id, token | To send notices to a phone | Until signed out |
| identity.mail | recipient, params | To send an email again if it fails | 14 days |
| identity.api_key | user_id, last_ip, last_used_at | To show what a key did last | Organization |

## Belonging to an organization

| Table | Fields | Purpose | How long |
| --- | --- | --- | --- |
| identity.organization | created_by, closing_by, created_from | Who started or closes it. The network address is there against abuse | Organization |
| identity.membership | user_id, role, extras, created_at, ended_at | What someone may do | Organization |
| identity.invitation | email, invited_by | To invite, also people without an account | Organization |
| identity.guest_place | invited_by | Which project a client is invited to | Organization |
| identity.join_request | user_id, decided_by | To ask to join by company address | Organization |
| identity.team | lead_id | Who leads a team | Organization |
| identity.team_member | user_id | Who is in a team | Organization |
| identity.sso | tested_as | To know that single sign-on works | Organization |
| identity.sso_person | user_id, subject, seen_at | To recognize someone who comes through their company | Organization |

## Work

| Table | Fields | Purpose | How long |
| --- | --- | --- | --- |
| work.client | created_by | Who added a client | Organization |
| work.client_contact | name, position, email, phone | Whom to call at a client | Organization |
| work.project | lead_id, created_by, deleted_by | Who answers for a project | Organization |
| work.project_member | principal_id, created_at | Who works on a project | Organization |
| work.project_update | author_id | Who judged a project's health | Organization |
| work.task | owner_id, created_by, deleted_by, title, description, client_note, custom | Who does what. Text can name people | Organization; 30 days in the trash |
| work.task_contributor | user_id | Who helps | Organization |
| work.change | actor_id, before, after | Who changed what, so that nothing is overwritten in silence | Organization |
| work.bulk_change | actor_id, steps | To undo a change of many tasks | Organization |
| work.repeat | created_by | Who made a repeating task | Organization |
| work.dependency | created_by | Who linked two tasks | Organization |
| work.baseline | created_by | Who kept a plan to compare with | Organization |
| work.saved_view | created_by, settings | A person's own way to look at tasks | Organization |
| work.template | created_by | Who made a template | Organization |
| work.template_version | created_by | Who changed it | Organization |
| work.time_off | user_id, first_on, last_on, created_by | To plan around absences. The reason is never asked | Organization |

## Time and money

Everyone sees all of their own. Others see hours only if they lead the project or may see money.

| Table | Fields | Purpose | How long |
| --- | --- | --- | --- |
| time_budget.time_entry | user_id, worked_on, seconds, note, created_by, rate_minor | To charge clients and keep to a budget | Organization |
| time_budget.timesheet | user_id, state, submitted_at, decided_by, reason | To approve a week | Organization |
| time_budget.running_timer | user_id, started_at, note | One timer that runs | Until it is stopped |
| time_budget.expense | user_id, description, amount_minor, approved_by | To pay back and charge | Organization |
| time_budget.person_role | user_id, role_id | Which rate applies | Organization |
| time_budget.rate | user_id, amount_minor | A rate for one person | Organization |
| time_budget.rate_card | created_by | Who made it | Organization |
| time_budget.billing_export | created_by, cancelled_by | Who handed over which hours | Organization |
| time_budget.billing_line | user_id, on_day, seconds | What an invoice rests on | Organization |

## Talking, files and approvals

| Table | Fields | Purpose | How long |
| --- | --- | --- | --- |
| collaboration.comment | author_id, body, words | What people tell each other | Organization |
| collaboration.comment_version | body | What it said before it was edited | Organization |
| collaboration.activity | actor_id, at, kind | What happened in a project | Organization |
| collaboration.approval_round | asked_by, wanted_by, decided_by, decided_name, reason, note | Proof of what a client agreed to. The name stays as signed | Organization |
| file.file | created_by, name | Who added a file | Organization |
| file.version | uploaded_by, shared_by, name | Who changed or shared it | Organization |
| file.upload | created_by, name | An unfinished upload | 7 days |

## Notices

| Table | Fields | Purpose | How long |
| --- | --- | --- | --- |
| notification.notice | user_id, actor_ids, read_at | A person's inbox | Organization |
| notification.choice | user_id, kinds | Which notices someone wants | Organization |
| notification.person | user_id, zone, quiet_from, quiet_to | When not to disturb someone | Organization |
| notification.delivery | mail_id, result | Whether an email was taken | Organization |

## Running it

| Table | Fields | Purpose | How long |
| --- | --- | --- | --- |
| ai.connection | added_by | Who connected a model | Organization |
| ai.run | asker_id | Who asked AI for something. Only they see the answer | 30 days after it ended |
| ai.step | data | What went to a model and came back, to find mistakes. May name people | 30 days after the request ended. At once when its draft is refused, or when AI is switched off before anyone took it |
| ai.proposal | draft, facts | What AI drafted, and the facts it rests on. May name people | 30 days after the request ended, or until it is refused or ends unused |
| platform.audit_event | actor_id, ip, device, detail | Who changed access, settings or money. Cannot be altered | As long as the organization, and 1 year after it closes, or 7 on Enterprise |
| platform.support_access | allowed_by, ended_by | Who let support look | Organization |
| platform.whole_export | asked_by | Who took a copy of everything | Organization |
| events.outbox | payload | News between the parts: ids and names of fields, never text | 1 day |
| events.event_log | envelope | The same | 14 days |
| events.held | envelope | News that a part could not handle | 30 days after it could |
| kit.idempotency | user_id, response | The answer to a request, so that sending it twice does it once | 1 day |

## Those who run Stratum

| Table | Fields | Purpose | How long |
| --- | --- | --- | --- |
| operator.staff | email, name | Who may sign in to the operator console | For good: it says who did what |
| operator.key | staff_id, last_used_at | Their passkeys. Only public halves | The same |
| operator.session | staff_id, ip | Where they signed in | The same |
| operator.action | staff_id, ip, reason, detail | What they did, and why | The same |

## Outside the database

- **Logs** hold ids, the kind of address asked for and errors. Values that the database quotes in an
  error are cut out before it is written.
- **Stripe**, once an organization pays, has what its owner typed there: name, email, address, card.
  Stripe keeps it by its own rules, also after the organization is deleted here.
- **Polis**, for single sign-on by SAML, has the sign-in address and certificate of the company. It
  is told to forget them when the connection or the organization goes.
