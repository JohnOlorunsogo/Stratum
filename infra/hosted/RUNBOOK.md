# When something goes wrong

Each alarm has its name here. Run commands in this folder on the server. Two help with everything:

```bash
docker compose ps
```

```bash
docker compose logs --since 15m --tail 200 core
```

Tell people when they notice: write a line or two into `notice.txt` beside the status page.

## PartIsDown

People cannot work if it is `core`. If it is `background`, notices, emails and live updates wait. If
it is `realtime`, screens refresh every 30 seconds instead of at once. If it is `ai`, only AI waits:
see "AI does not answer".

1. `docker compose ps` says whether it restarts again and again. Its log says why.
2. Did a new version just go out? Go back to the one before:
   README, "New versions".
3. Out of memory shows as exit code 137. See MemoryIsShort.
4. `docker compose up -d --wait` starts what stopped.

"Only 1 copy of core answers" means that nobody notices yet. Look why the other one stops.

## RequestsFail

1. The log of `core` has a line for each, with the kind of address and a trace id.
2. All kinds of addresses: look at `postgres` and `openfga` first. One kind: probably the last new
   version. Go back to the one before.

## RequestsAreSlow

1. `docker stats --no-stream` shows which part is busy.
2. "slow request" in the log of `core` names the kinds of addresses.
3. `docker compose exec postgres psql -U postgres -c "SELECT pid, now() - query_start AS since, wait_event, left(query, 80) FROM pg_stat_activity WHERE state <> 'idle' ORDER BY since DESC"`
   shows what the database works on.

## PermissionsUnanswered

Nobody gets more access than they had: reads go on for a minute from recent answers, and all changes
are refused. `docker compose logs --tail 100 openfga`, then `docker compose restart openfga`. Core
finds it again by itself.

## EventsWait

Changes are saved, but live updates, notices, emails and the audit log are late. Nothing is lost.

1. `docker compose logs --tail 100 background`, then `docker compose restart background`.
2. It works them off in order, thousands a minute.

## ScreensAreCutOff

`docker compose restart valkey realtime`. Valkey holds nothing that is not elsewhere too.

## MeasuringStopped

Background runs but gets no answer from the database, and most other alarms are blind meanwhile.
`docker compose ps postgres` and `docker compose logs --tail 100 postgres background`.

## StillAlive

Always on, and never sent to you. If the service at `HEARTBEAT_URL` says that it hears nothing, the
server, `prometheus` or `alertmanager` is down, or the server has no way out:
`docker compose ps`, then `docker compose logs --tail 50 alertmanager`.

## JobFails

The operator console says which, since when and why. Most depend on something outside: emails on the
email provider, payments on Stripe, scans on `clamav`. They try again by themselves.

## JobIsSilent

It hangs. `docker compose restart background`, or `ai` if the name of the job has
"model" or "AI" in it. Files that were being checked are checked again, and requests to AI begin
anew.

## EventsHeld

A reader failed at these five times and went on without them. After the cause is mended:

```bash
docker compose exec background python -m core.background replay READER
```

## AuditLogAltered

The audit log of an organization does not add up any more: somebody changed or removed records with
access to the database itself. Treat it as a break-in.

1. Do not repair anything. Take a copy: `docker compose exec -u postgres backup pgbackrest backup`.
2. `docker compose exec background python -m core.operator check-audit` names the organizations.
3. Restore a copy from before beside it (`restore-organization.sh` shows how) and compare.
4. Go on with "Somebody got in".

## DiskFills

1. `df -h / && docker system df`
2. `docker system prune -f && docker builder prune -f` removes what old versions left.
3. If `postgres` grows, look whether ChangesAreNotBackedUp is on too: up to 10 GB of changes wait
   until they can be sent. Never delete anything in `pg_wal`.
4. Files grow with use: make the disk larger.

## MemoryIsShort

`docker stats --no-stream`. ClamAV needs 2 GB and twice that for a moment each day. Give the server
more memory rather than taking it from PostgreSQL.

## ChangesAreNotBackedUp

A full bucket, a limit on requests in a day, a key that ended, or the provider is down.

```bash
docker compose exec -u postgres postgres pgbackrest check
```

It says what is wrong. Changes are kept here and sent when it works again, but no more
than 10 GB of them: after half a day or more the oldest are dropped, and only a new full copy, which
it makes by itself, closes the gap.

## BackupIsOld

`docker compose logs --tail 100 backup`. Then the same as above.

---

## AI does not answer

Everything else goes on without it, and each form that AI helps with also works by hand. So there is
time. Customers bring their own models, so first find out whose side it is on.

1. **Nobody gets a draft.** `docker compose ps ai`, then `docker compose restart ai`. Nothing is
   lost: requests begin anew. One that waited for more than 10 minutes ends and says so.
2. **Only one organization.** Its administrators see under Settings, AI what the last test of their
   model ran into. For us, each request leaves a line with the reason, and never what was asked:

   ```bash
   docker compose logs --since 1h ai | grep "a request to AI ended"
   ```

   | `why`                                       | Whose turn it is                                                          |
   | ------------------------------------------- | ------------------------------------------------------------------------- |
   | `null`                                      | Nobody's. It went well, or the person stopped it                          |
   | `key`, `money`, `model`, `address`, `limit` | Their administrator's: the key, the credit, the name, their own limit     |
   | `busy`, `slow`, `down`, `odd`               | Their provider's, or whoever runs the box. Often over by itself           |
   | `no_answer`, `not_good`                     | The model is too weak for this. A larger one helps                        |
   | `off`                                       | Someone switched it off, we stopped it, or the plan or organization ended |
   | `late`, `crashed`                           | Ours. `docker compose logs --since 1h ai` has the error before that line  |

3. **A box on our own network** (`CORE_AI_NEAR` in `extra.env`). See whether the worker reaches it,
   with the address from there. `401` or `404` is fine too: it answers.

   ```bash
   docker compose exec ai python -c "import urllib.request as r; print(r.urlopen('http://ADDRESS/v1/models', timeout=5).status)"
   ```

   After a change in `extra.env`: `docker compose up -d --wait`. A box with another address than
   before has to be connected anew by the customer, because its key was given for the old one.

## Stop AI for everyone

When a draft shows what it should not, texts go where they should not, or you are not sure. It costs
nobody any work.

1. In the operator console under **System**: **Stop AI for everyone**, with the reason. Calls that
   are under way end within seconds, and nothing more is sent to any model. That holds for
   organizations that were let in before, too.
2. The console does not open? This does the same. It is not in the operators' log, so write down when
   and why:

   ```bash
   docker compose exec postgres psql -U postgres -d core -c "UPDATE ai.stop SET stopped = true, let_in = '{}', changed_at = now()"
   ```

3. If even that is in doubt: `docker compose stop ai`. No other program can call a model. Requests
   then wait, and end 10 minutes later.
4. What each organization chose stays, and what AI wrote is kept for 30 days, so you can look into
   it. Did personal data get out? Go on with "Somebody got in", from step 3.
5. To open it again, let one organization in first, on its page in the console.

## Somebody got in

1. Close the door first. One person: end their sessions from the operator console, or have an
   administrator remove them. Our own secrets: the table below.
2. Were they on the server itself? Then nothing on it can be trusted. Start a new one, restore to a
   moment before they came, and change every secret.
3. Write down what you saw and when, from the first moment. Keep logs: `docker compose logs > copy`.
4. Find out which organizations it touches. Their audit log says what was opened and exported.
5. If personal data was reached, the firms must hear of it **without delay**, and the authority
   within 72 hours of the moment you knew. Call counsel before you write.

### New secrets

Keep a copy of the old `.env` first. Change the lines, then do what the table says, and last
`docker compose up -d --wait`.

| Secret                                                                             | What to do                                                                                                                                                                                                                                                                                                                                         |
| ---------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DB_…`                                                                             | `docker compose up -d --wait postgres`, then `docker compose exec postgres sh /docker-entrypoint-initdb.d/02-passwords.sh`. Core has no database until the last step                                                                                                                                                                               |
| `SECRET_KEY`                                                                       | A new one in front of the old one: `new","old`. After the last step, `docker compose exec operator python -m core.operator reseal`. Only then take the old one away, and `docker compose up -d --wait` again. That signs everyone out, and ends open invitations, links in emails and all recovery codes made before: tell people to make new ones |
| `BACKUP_KEY_…`                                                                     | New at the provider of the storage. Then nothing more                                                                                                                                                                                                                                                                                              |
| `BACKUP_SECRET`                                                                    | Only together with a new, empty bucket in `BACKUP_BUCKET`. The copies in the old bucket open with the old secret alone, so keep both for 35 days                                                                                                                                                                                                   |
| `STORAGE_KEY_…`                                                                    | Both lines, the ID too. **After** the last step the old one still opens all files, until `docker compose exec garage /garage key delete --yes OLD_ID`                                                                                                                                                                                              |
| `VALKEY_SECRET`, `OPENFGA_SECRET`, `REALTIME_SECRET`, `SAML_KEY`, `POLIS_SESSIONS` | Nothing more                                                                                                                                                                                                                                                                                                                                       |
| `CF_TUNNEL_TOKEN`                                                                  | New in the Cloudflare dashboard. Nobody gets in until the last step                                                                                                                                                                                                                                                                                |
| `POLIS_ENCRYPTION_KEY`, `POLIS_VERIFIER`                                           | Leave them if you can. With new ones, each customer has to connect their single sign-on again                                                                                                                                                                                                                                                      |

## Someone wants their account deleted and cannot sign in

Make sure that it is them: ask for a reply from the address of the account.

```bash
docker compose exec background python -m core.operator forget someone@example.com
```

The copies still have them for up to 43 days. If you restore everything from one, run it again.

## A new key for encryption, once a year

`SECRET_KEY` in `.env` may be several, separated by `","`: the first is used, the others still open
what they closed. Add a new one in front. Take the oldest away a year later.
