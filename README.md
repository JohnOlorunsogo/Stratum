# Delivery platform

Plan, time, budget and client approval for firms that deliver projects for clients. `delivery-platform` is a working name.

- [Blueprint](docs/blueprint/blueprint.md): what the product is and why
- [Plan](docs/plan.md): the phases and the gate for each
- [Roadmap](docs/roadmap.md): every Release 1 requirement and its phase
- [Decisions](docs/decisions/): where we depart from the blueprint

## Run it

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 24 with corepack.

```bash
make setup   # install dependencies, start the stack, migrate, seed
make dev     # run Core, Background, Realtime and the web app
make check   # everything the pipeline runs
```

The local stack uses ports in the 5xxxx range so it does not collide with a Postgres or Redis you already run.
