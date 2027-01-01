# Stratum on one server

Everything on one Linux server with Docker, for a first group of firms. It needs 4 processors, 16 GB
of memory, 100 GB of disk or more, and Docker with Compose 2.30 or later.

## What you need first

| What                                         | For                                                                    |
| -------------------------------------------- | ---------------------------------------------------------------------- |
| A name, such as `app.example.com`            | It, and two more for files and single sign-on. See "The way in"        |
| An email provider that takes SMTP            | Sign-up links, notices, alarms. Set SPF, DKIM and DMARC as it says     |
| Storage that speaks S3, with another company | Backups. See "A place for backups"                                     |
| A disk that the provider encrypts            | The database and the files lie on it as they are                       |
| A Cloudflare Tunnel                          | People come in through it, so no port has to be open. See "The way in" |

## Start

```bash
./prepare.sh app.example.com
```

This makes `.env` with new secrets. Fill in what is empty there. **Keep a copy of `.env` somewhere
safe and apart from the backups.** Without it nobody can read them, you included.

```bash
docker compose up -d --build --wait
```

Then sign up at your address. For more settings, such as Google, Microsoft, Stripe, phones and
AI models on your own network, write them into `extra.env`, which `prepare.sh` made too.
`services/core/.env.example` lists them.

### The way in

`compose.override.yaml` closes all ports and starts `cloudflared`, which reaches out to Cloudflare.
Docker Compose reads that file by itself. In the Cloudflare dashboard:

1. Make a tunnel and put its token into `.env` as `CF_TUNNEL_TOKEN`
2. Give it three public hostnames: `APP_HOST`, `FILES_HOST` and `SSO_HOST` as they are in `.env`. Each
   leads to `https://web:443`
3. For each, under TLS, turn on **No TLS Verify** and **Match SNI to Host**. Without the second, every
   request fails: Caddy has no certificate for the name `web`

The free certificate of Cloudflare covers `app.example.com` but not `files.app.example.com`, which is
what `prepare.sh` writes. Choose names one level deep in `.env` before the first start, such as
`files-app.example.com` and `sso-app.example.com`, or pay for Advanced Certificate Manager.

**Without Cloudflare**: delete `compose.override.yaml`, let all three names lead to the server (A and
AAAA records), and open ports 80 and 443, 443 also for UDP. The override also gives the database
memory for a server with 128 GB, so look at that part on a smaller one.

### A place for backups

Whoever gets into this server gets the key for the backups too, and could delete them. So the storage
itself must refuse that. At its provider:

1. A bucket for this alone, with **versioning** on
2. A rule that keeps each deleted or replaced version for **7 days** and then removes it, best with
   object lock for the same 7 days
3. A key for this bucket alone that may read, write, list and delete files, but **not** delete versions
   or change the settings of the bucket
4. No limit on requests in a day that this could reach. It asks about 2,000 times a day for lists, and
   as often to read. A free account may stop sooner, and then nothing is copied until the next day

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
ssh -L 8002:localhost:8002 you@SERVER
```

`SERVER` is its address in your own network or on Tailscale: SSH does not come through the tunnel.

`ssh -L 9090:localhost:9090` shows the measurements and which alarms are on in the same way.

## New versions

```bash
git pull && ./update.sh
```

People go on working meanwhile. If a new version fails before it takes over, the old one stays.

### By itself

`.github/workflows/deploy.yaml` does this for each commit on `main` once `check` has passed for it. It
reaches the server over Tailscale. Start the server by hand once before, from a clone in `~/stratum`:
changes made to tracked files there are lost at the next deploy. The user it signs in as must be
allowed to use Docker, which is as good as root. It needs these secrets in GitHub:

| Secret                                  | What it is                                                                           |
| --------------------------------------- | ------------------------------------------------------------------------------------ |
| `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_SECRET` | A Tailscale OAuth client that may write `auth_keys`, with the tag `tag:ci`           |
| `DEPLOY_HOST`, `DEPLOY_USER`            | The Tailscale address of the server, and who to sign in as                           |
| `DEPLOY_SSH_KEY`                        | A private key for this alone, without a passphrase. Its public half is on the server |
| `DEPLOY_KNOWN_HOSTS`                    | What the command below prints on the server, with `HOST` the same as `DEPLOY_HOST`   |

```bash
echo "HOST $(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)"
```

The access rules of Tailscale must let `tag:ci` reach the server on port 22, and nothing else.

Starting the workflow by hand deploys the newest `main` without waiting for `check`.

### Back to an older one

To go back, check out the version before and run `./update.sh` again. The database keeps its changes:
the rule for writing them is that they only add, so the version before still works. Nothing checks
that rule by itself yet, so read the migrations between the two versions first.

## Backups

Each change to the database leaves the server within a minute, files every ten minutes, and a full
copy once a day. All of it is encrypted here first and kept for 35 days.

If the storage refuses them, up to 10 GB of changes wait on the server, half a day or more. Then the
oldest are dropped, so that the disk does not fill and stop everything. Once the storage answers
again, a full copy is made at once. Until then, nothing after the gap can be brought back.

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
