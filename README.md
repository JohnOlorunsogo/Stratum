# Stratum

Plan, time, budget and client approval for firms that deliver projects for clients.

## Run it

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 24 with corepack.

```bash
make setup   # install dependencies, start the stack, migrate, seed
make dev     # run Core, Background, Realtime and the web app
make check   # everything the pipeline runs
```

The local stack uses ports in the 5xxxx range so it does not collide with a Postgres or Redis you already run.
