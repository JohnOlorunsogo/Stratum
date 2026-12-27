from collections.abc import AsyncIterator
from uuid import uuid7

import httpx
import pytest

from core.kit.authz import Authz, AuthzUnavailable, Grant
from core.kit.authz_model import MODEL, ORG_ACTIONS, PROJECT_ACTIONS, PROJECT_ROLES
from core.kit.config import settings
from core.kit.errors import Problem
from core.kit.events import TRANSIENT

# The blueprint's project role table: lead, manager, contributor, viewer, client
TABLE = {
    "can_view_internal": "YYYY-",
    "can_view": "YYYYY",
    "can_create_task": "YYY--",
    "can_edit_any_task": "YY---",
    "can_edit_own_task": "YYY--",
    "can_trash_any_task": "YY---",
    "can_trash_own_task": "YYY--",
    "can_comment_internal": "YYY--",
    "can_comment": "YYY-Y",
    "can_log_time": "YYY--",
    "can_approve_time": "YY---",
    "can_view_budget": "YY---",
    "can_change_budget": "Y----",
    "can_share_with_client": "YY---",
    "can_approve_deliverable": "----Y",
    "can_manage": "Y----",
}
ORG_TABLE = {
    "owner": {
        "can_own", "can_administer", "can_list_people", "can_create_project", "can_manage_billing",
    },
    "administrator": {"can_administer", "can_list_people", "can_create_project"},
    "member": {"can_list_people", "can_create_project"},
    "guest": set(),
    "finance": {"can_view_finance"},
    "billing": {"can_manage_billing"},
    "auditor": {"can_read_audit"},
}  # fmt: skip


@pytest.fixture(scope="session")
async def authz() -> AsyncIterator[Authz]:
    a = Authz(settings().openfga_url, settings().openfga_store)
    await a.start()
    yield a
    await a.close()


def test_the_tables_cover_every_action() -> None:
    assert set(TABLE) == set(PROJECT_ACTIONS)
    assert set().union(*ORG_TABLE.values()) == set(ORG_ACTIONS)


async def test_an_overloaded_engine_is_waited_for(authz: Authz) -> None:
    """Held events are for events at fault, and this is not the event's."""
    busy = Authz("http://engine.test", "x")
    for status in (409, 429, 500, 503):
        busy._http = httpx.AsyncClient(
            base_url="http://engine.test",
            transport=httpx.MockTransport(lambda _, s=status: httpx.Response(s)),
        )
        with pytest.raises(TRANSIENT):
            await busy.set_grants(add=[Grant("user:a", "member", "organization:b")], remove=[])


async def test_starting_again_reuses_the_model(authz: Authz) -> None:
    again = Authz(settings().openfga_url, settings().openfga_store)
    await again.start()
    assert (again._path, again._model) == (authz._path, authz._model)
    await again.close()


@pytest.mark.parametrize("role", PROJECT_ROLES)
async def test_project_roles(authz: Authz, role: str) -> None:
    user, project = uuid7(), f"project:{uuid7()}"
    await authz.set_grants(add=[Grant(f"user:{user}", role, project)], remove=[])
    column = PROJECT_ROLES.index(role)
    for action, row in TABLE.items():
        got = await authz.allowed(user, action, project, change=False)
        assert got == (row[column] == "Y"), action


@pytest.mark.parametrize("role", ORG_TABLE)
async def test_organization_roles(authz: Authz, role: str) -> None:
    user, org = uuid7(), f"organization:{uuid7()}"
    await authz.set_grants(add=[Grant(f"user:{user}", role, org)], remove=[])
    held = {a for a in ORG_ACTIONS if await authz.allowed(user, a, org, change=False)}
    assert held == ORG_TABLE[role]


async def test_an_open_project_is_visible_to_members_but_not_guests(authz: Authz) -> None:
    member, guest, org, project = uuid7(), uuid7(), uuid7(), f"project:{uuid7()}"
    await authz.set_grants(
        add=[
            Grant(f"user:{member}", "member", f"organization:{org}"),
            Grant(f"user:{guest}", "guest", f"organization:{org}"),
            Grant(f"organization:{org}#can_list_people", "open_to_org", project),
        ],
        remove=[],
    )
    assert await authz.allowed(member, "can_view_internal", project, change=False)
    assert not await authz.allowed(member, "can_create_task", project, change=False)
    assert not await authz.allowed(guest, "can_view", project, change=False)


async def test_a_team_brings_its_members_but_cannot_be_a_client(authz: Authz) -> None:
    user, team, project = uuid7(), uuid7(), f"project:{uuid7()}"
    await authz.set_grants(
        add=[
            Grant(f"user:{user}", "member", f"team:{team}"),
            Grant(f"team:{team}#member", "contributor", project),
        ],
        remove=[],
    )
    assert await authz.allowed(user, "can_create_task", project, change=True)
    with pytest.raises(httpx.HTTPStatusError):
        await authz.set_grants(add=[Grant(f"team:{team}#member", "client", project)], remove=[])


async def test_grants_can_be_repeated_and_removed(authz: Authz) -> None:
    user, project = uuid7(), f"project:{uuid7()}"
    grant = Grant(f"user:{user}", "lead", project)
    for _ in range(2):
        await authz.set_grants(add=[grant], remove=[])
    assert await authz.which(user, "can_manage", [project, "project:x"]) == {project}
    for _ in range(2):
        await authz.set_grants(add=[], remove=[grant])
    assert not await authz.allowed(user, "can_manage", project, change=True)


async def test_outsiders_get_404_and_insiders_403(authz: Authz) -> None:
    viewer, outsider, project = uuid7(), uuid7(), f"project:{uuid7()}"
    await authz.set_grants(add=[Grant(f"user:{viewer}", "viewer", project)], remove=[])
    for user, status in ((viewer, 403), (outsider, 404)):
        with pytest.raises(Problem) as e:
            await authz.require_change(user, "can_create_task", project, visible="can_view")
        assert e.value.status == status


async def test_when_the_engine_is_down_known_reads_continue_and_changes_stop() -> None:
    a = Authz(settings().openfga_url, settings().openfga_store)
    await a.start()
    user, project = uuid7(), f"project:{uuid7()}"
    await a.set_grants(add=[Grant(f"user:{user}", "lead", project)], remove=[])
    assert await a.allowed(user, "can_view", project, change=False)
    await a._http.aclose()
    a._http = httpx.AsyncClient(base_url="http://127.0.0.1:9")
    assert await a.allowed(user, "can_view", project, change=False)
    with pytest.raises(AuthzUnavailable):
        await a.allowed(user, "can_view", project, change=True)
    with pytest.raises(AuthzUnavailable):
        await a.allowed(uuid7(), "can_view", project, change=False)
    a._recent[str(user), "can_view", project] = (-1e9, True)
    with pytest.raises(AuthzUnavailable):
        await a.allowed(user, "can_view", project, change=False)
    await a.close()


async def test_an_engine_that_is_down_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    asked, down, now = 0, True, 1000.0

    def answer(request: httpx.Request) -> httpx.Response:
        nonlocal asked
        asked += 1
        return httpx.Response(503) if down else httpx.Response(200, json={"allowed": True})

    a = Authz("http://engine.test", "none")
    a._http = httpx.AsyncClient(
        base_url="http://engine.test", transport=httpx.MockTransport(answer)
    )
    monkeypatch.setattr("core.kit.authz.time.monotonic", lambda: now)

    async def ask() -> bool:
        return await a.allowed(uuid7(), "can_view", "project:1", change=False)

    for _ in range(20):
        with pytest.raises(AuthzUnavailable):
            await ask()
    assert asked == 5
    # A second later one question finds out for all
    now += 1.1
    for _ in range(3):
        with pytest.raises(AuthzUnavailable):
            await ask()
    assert asked == 6
    down, now = False, now + 1.1
    assert [await ask() for _ in range(3)] == [True] * 3
    assert asked == 9
    await a.close()


def test_every_action_names_real_roles() -> None:
    project = next(t for t in MODEL["type_definitions"] if t["type"] == "project")
    assert {r for roles in PROJECT_ACTIONS.values() for r in roles} <= set(project["relations"])
