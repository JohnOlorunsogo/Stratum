# Stratum on one server

Everything on one Linux server with Docker, for a first group of firms. It needs 4 processors, 16 GB
of memory, 100 GB of disk or more, and Docker with Compose 2.30 or later.

## What you need first

| What                                         | For                                                                            |
| -------------------------------------------- | ------------------------------------------------------------------------------ |
| A name, such as `app.example.com`            | It, `files.` and `sso.` before it must lead to the server (A and AAAA records) |
| An email provider that takes SMTP            | Sign-up links, notices, alarms. Set SPF, DKIM and DMARC as it says             |
| Storage that speaks S3, with another company | Backups. See "A place for backups"                                             |
| A disk that the provider encrypts            | The database and the files lie on it as they are                               |
| Ports 80 and 443 open, all others closed     | 443 also for UDP                                                               |

## Start

```bash
./prepare.sh app.example.com
```

This makes `.env` with new secrets. Fill in what is empty there. **Keep a copy of `.env` somewhere
safe and apart from the backups.** Without it nobody can read them, you included.

```bash
docker compose up -d --build --wait
```

Then sign up at your address. For more settings, such as Google, Microsoft, Stripe and phones, write
them into `extra.env`, which `prepare.sh` made too. `services/core/.env.example` lists them.

### A place for backups

Whoever gets into this server gets the key for the backups too, and could delete them. So the storage
itself must refuse that. At its provider:

1. A bucket for this alone, with **versioning** on
2. A rule that keeps each deleted or replaced version for **7 days** and then removes it, best with
   object lock for the same 7 days
3. A key for this bucket alone that may read, write, list and delete files, but **not** delete versions
   or change the settings of the bucket

Then you have a week to notice. `docker compose logs backup` must show no refusals after the first
hour. What people delete leaves the backups after at most 43 days: 35, one for the daily copy and
these 7.

### Is anybody listening?

An alarm cannot tell you that the alarms are off. Make a check at a service that expects a sign of
life, such as healthchecks.io, every 5 minutes with 5 more to spare, and give its address as `HEARTBEAT_URL`. Watch the
core actions from another computer too: `infra/probe`.

## The operator console

It listens on the server alone. Make yourself an operator:

```bash
docker compose exec operator python -m core.operator add you@example.com "Your Name"
```

Open a tunnel from your computer, then the link that the command printed:

```bash
ssh -L 8002:localhost:8002 you@app.example.com
```

`ssh -L 9090:localhost:9090` shows the measurements and which alarms are on in the same way.

## New versions

```bash
git pull && ./update.sh
```

People go on working meanwhile. If a new version fails before it takes over, the old one stays.

To go back, check out the version before and run `./update.sh` again. The database keeps its changes:
the rule for writing them is that they only add, so the version before still works. Nothing checks
that rule by itself yet, so read the migrations between the two versions first.

## Backups

Each change to the database leaves the server within a minute, files every ten minutes, and a full
copy once a day. All of it is encrypted here first and kept for 35 days.

| What happened                       | What to run                                                  |
| ----------------------------------- | ------------------------------------------------------------ |
| One firm deleted something it needs | `./restore-organization.sh ID "2027-01-31 14:00:00+00"`      |
| The server is gone, or its data     | A new server, the old `.env`, then `./restore-everything.sh` |

After the server is lost, start only one new one: two would write over the same copies.

Try both every three months on another computer: `try/drill.py` does that by itself.

## The outside check

`infra/probe/probe.py` uses Stratum every minute as a person would, writes to you when that fails
and makes a public status page. Run it on another machine. Its first lines say how.

## To try all this on your own computer

```bash
try/try.sh up
```

It is at https://stratum.localhost then, with email at http://localhost:59025. `try/drill.py` goes
through the worst day there: one firm restored, an alarm, the server lost. `try/try.sh down` deletes
it all.
