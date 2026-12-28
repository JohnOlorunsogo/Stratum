"""Every endpoint about projects and tasks, called by every role: who may, who is refused, and that
people who are not on a private project learn nothing of it."""

from typing import Any

import pytest

from tests.test_cross_tenant import CASES, PLAIN, _dns  # noqa: F401
from tests.world import Org, World

OUTSIDE = ("guest", "member", "administrator")
# Each may do all that the ones before it may
INSIDE = ("viewer", "contributor", "manager", "lead")
P, T = "/projects/{project_id}", "/tasks/{task_id}"

# The first role on the project that may. Those before it are told 403, everyone outside it 404
FROM = {
    "viewer": (
        f"GET {P}", f"GET {P}/members", f"GET {P}/clients",
        f"GET {P}/updates", f"GET {P}/views", f"POST {P}/views",
        f"GET {P}/bulk-changes", "GET /tasks", f"GET {T}", f"GET {T}/history",
        f"GET {P}/summary", f"GET {P}/plan", f"GET {P}/outline", f"GET {P}/approvals",
        # What their client sees
        f"GET /portal{P}", f"GET /portal{P}/comments",
        f"GET /portal{P}/files/{{file_id}}/versions/{{number}}/link",
        f"GET /portal{P}/files/{{file_id}}/versions/{{number}}/pictures",
        "GET /comments", "GET /comments/{comment_id}/versions", f"GET {P}/activity",
        "GET /files", "GET /files/{file_id}", "GET /files/{file_id}/versions",
        "GET /files/{file_id}/versions/{number}/link",
        "GET /files/{file_id}/versions/{number}/pictures",
        "GET /matching-tasks", "POST /imports", "POST /imports/check", "GET /expenses",
        "PUT /notification-preferences/projects/{project_id}",
        "DELETE /notification-preferences/projects/{project_id}",
    ),
    "contributor": (
        "POST /tasks", f"GET {P}/trash", f"POST {P}/bulk-copy", f"POST {P}/bulk-fit",
        # Of tasks that are not theirs, nothing changes: test_bulk.py
        f"POST {P}/bulk-edit", f"POST {P}/bulk-trash", "POST /time-entries", "POST /timer",
        "POST /expenses", "POST /comments", "POST /uploads",
    ),
    "manager": (
        "POST /files/{file_id}/versions/{number}/share", "POST /approvals",
        "POST /approvals/{approval_id}/withdraw",
        "POST /files/{file_id}/versions/{number}/unshare",
        f"PATCH {T}", f"DELETE {T}", f"POST {P}/bulk-move", f"POST {P}/labels",
        f"PUT {P}/labels/{{label_id}}", f"DELETE {P}/labels/{{label_id}}",
        f"PUT {P}/views/{{view_id}}", f"DELETE {P}/views/{{view_id}}",
        f"PUT {T}/dependencies/{{before_id}}", f"DELETE {T}/dependencies/{{before_id}}",
        f"PUT {T}/repeat", f"DELETE {T}/repeat",
        f"POST {P}/schedule:preview", f"POST {P}/schedule", f"POST {P}/baselines",
        f"GET {P}/rates", f"GET {P}/budget", "POST /exports/billing",
    ),
    "lead": (
        f"PATCH {P}", f"DELETE {P}", f"POST {P}/archive", f"POST {P}/unarchive", f"POST {P}/export",
        f"POST {P}/updates", f"POST {P}/fields", f"PUT {P}/fields/{{field_id}}",
        f"DELETE {P}/fields/{{field_id}}", f"POST {P}/members",
        f"PATCH {P}/members/{{principal_id}}", f"DELETE {P}/members/{{principal_id}}",
        f"POST {P}/clients", f"DELETE {P}/clients/invitations/{{invitation_id}}",
        f"POST {P}/statuses", f"PUT {P}/statuses/order", f"PUT {P}/statuses/{{status_id}}",
        f"DELETE {P}/statuses/{{status_id}}", "POST /templates", f"PUT {P}/budget",
        "POST /rate-cards",
    ),
}  # fmt: skip
ROLE = {case: role for role, cases in FROM.items() for case in cases}
# About hours and money, which only leads and managers know of. In turn, on one organization
HOURS: dict[str, tuple[int, int, int, int]] = {
    "PATCH /time-entries/{entry_id}": (404, 404, 403, 403),
    "DELETE /time-entries/{entry_id}": (404, 404, 403, 403),
    "POST /time-entries/{entry_id}/correct": (404, 404, 409, 409),
    "GET /timesheets/{sheet_id}": (404, 404, 200, 200),
    # The second one is told that the first was faster
    "POST /timesheets/{sheet_id}/approve": (404, 404, 200, 412),
    "POST /timesheets/{sheet_id}/return": (404, 404, 200, 412),
    "PUT /rate-cards/{card_id}": (404, 404, 403, 200),
    "DELETE /rate-cards/{card_id}": (404, 404, 403, 204),
    "PATCH /expenses/{expense_id}": (404, 404, 200, 412),
    "DELETE /expenses/{expense_id}": (404, 404, 204, 404),
    "POST /expenses/{expense_id}/approve": (404, 404, 200, 412),
    "POST /expenses/{expense_id}/reopen": (404, 404, 200, 200),
    # Only clients do anything in the portal, whatever anyone else may do elsewhere
    "POST /portal/approvals/{approval_id}/decide": (403, 403, 403, 403),
    "POST /portal/projects/{project_id}/comments": (403, 403, 403, 403),
    "PATCH /portal/projects/{project_id}/comments/{comment_id}": (403, 403, 403, 403),
    "DELETE /portal/projects/{project_id}/comments/{comment_id}": (403, 403, 403, 403),
    "DELETE /comments/{comment_id}": (403, 403, 204, 404),
    # Nobody rewrites what someone else said
    "PATCH /comments/{comment_id}": (403, 403, 403, 403),
    # Of someone else: only they go on with it
    "GET /uploads/{upload_id}": (404, 404, 404, 404),
    "POST /uploads/{upload_id}/complete": (404, 404, 404, 404),
    "DELETE /uploads/{upload_id}": (404, 404, 404, 404),
    "PATCH /files/{file_id}": (403, 403, 200, 412),
    "DELETE /files/{file_id}": (403, 403, 204, 404),
    "GET /exports/billing/{export_id}/csv": (404, 404, 200, 200),
    "POST /exports/billing/{export_id}/cancel": (404, 404, 204, 204),
}

# Others, by what they answer to: guest, member, administrator. On the project, all are members
ELSE: dict[str, tuple[int, int, int]] = {
    # A guest finds nothing here but the portal and their own notices
    "GET /projects": (404, 200, 200),
    # Those they are the client of, which is none
    "GET /portal/projects": (200, 200, 200),
    "GET /plan": (404, 200, 200),
    **dict.fromkeys(
        (
            "PUT /plan",
            "GET /plan/offers",
            "POST /plan/payment",
            "POST /plan/payment/check",
            "POST /plan/cancel",
            "POST /plan/keep",
            "POST /plan/invoices",
        ),
        (404, 403, 403),
    ),
    "POST /closing": (404, 403, 403),
    "DELETE /closing": (404, 403, 403),
    # Only an owner opens the door. An administrator can close it
    "GET /support-access": (404, 403, 200),
    "POST /support-access": (404, 403, 403),
    "DELETE /support-access": (404, 403, 204),
    "GET /job-roles": (404, 200, 200),
    "POST /job-roles": (404, 403, 201),
    "PUT /job-roles/{role_id}": (404, 403, 200),
    "DELETE /job-roles/{role_id}": (404, 403, 204),
    "PUT /members/{user_id}/job-roles": (404, 403, 200),
    "GET /rate-cards": (404, 403, 200),
    # Only of projects whose money they look after
    "GET /billing": (404, 200, 200),
    "GET /exports/billing": (404, 200, 200),
    # Their own time, of which there is none
    "GET /time-entries": (404, 200, 200),
    "GET /timesheets": (404, 200, 200),
    "GET /timer": (404, 200, 200),
    "PATCH /timer": (404, 404, 404),
    "POST /timer/stop": (404, 409, 409),
    "DELETE /timer": (404, 204, 204),
    "GET /weeks/{week_on}": (404, 200, 200),
    "POST /weeks/{week_on}/submit": (404, 409, 409),
    "POST /weeks/{week_on}/withdraw": (404, 409, 409),
    "POST /projects": (404, 201, 201),
    "GET /my-work": (404, 200, 200),
    # Finds nothing of it: `secrets`
    "GET /search/projects": (404, 200, 200),
    "GET /search/tasks": (404, 200, 200),
    "GET /search/comments": (404, 200, 200),
    "GET /recent-activity": (404, 200, 200),
    # Everyone's own
    "GET /notifications": (200, 200, 200),
    "GET /notifications/unread-count": (200, 200, 200),
    "POST /notifications/read": (204, 204, 204),
    "GET /notification-preferences": (200, 200, 200),
    "PATCH /notification-preferences": (200, 200, 200),
    "GET /deleted-projects": (404, 200, 200),
    "GET /closed-projects": (404, 404, 200),
    f"POST {P}/take-access": (404, 404, 204),
    f"POST {P}/restore": (404, 404, 204),
    "GET /members/{user_id}/open-tasks": (404, 404, 200),
    # Of someone else, and in the trash of a project some of them can open
    f"POST {T}/restore": (404, 404, 404),
    "POST /bulk-changes/{change_id}/undo": (404, 404, 404),
    "GET /clients": (404, 200, 200),
    "POST /clients": (404, 201, 201),
    "GET /clients/{client_id}": (404, 200, 200),
    "PATCH /clients/{client_id}": (404, 403, 200),
    "DELETE /clients/{client_id}": (404, 403, 204),
    "GET /calendars": (404, 200, 200),
    "POST /calendars": (404, 403, 201),
    "PUT /calendars/{calendar_id}": (404, 403, 200),
    "DELETE /calendars/{calendar_id}": (404, 403, 204),
    "GET /starters": (404, 200, 200),
    "GET /starters/{key}": (404, 200, 200),
    "GET /templates": (404, 200, 200),
    "GET /templates/{template_id}": (404, 200, 200),
    "PUT /templates/{template_id}": (404, 403, 200),
    "DELETE /templates/{template_id}": (404, 403, 204),
    # An administrator may, but not with a project that is closed to them
    "POST /templates/{template_id}/versions": (404, 403, 404),
    "GET /holiday-countries": (404, 403, 200),
    "GET /public-holidays": (404, 403, 200),
    # Someone else's
    "GET /members/{user_id}/time-off": (404, 404, 200),
    "POST /members/{user_id}/time-off": (404, 404, 201),
    "DELETE /time-off/{time_off_id}": (404, 404, 204),
    "GET /teams": (404, 200, 200),
    "POST /teams": (404, 403, 201),
    "PATCH /teams/{team_id}": (404, 403, 200),
    "DELETE /teams/{team_id}": (404, 403, 204),
}
# These show an administrator the name and code of a project they are not on, and nothing else of it
NAMES = {"GET /closed-projects", "GET /deleted-projects"}


async def call(world: World, org: Org, case: str, role: str) -> Any:
    outside = role in OUTSIDE
    who = await (
        world.join(org, "administrator" if role == "administrator" else "guest" if role == "guest"
                   else "member")
        if outside
        else world.join(org, project_role=role)
    )  # fmt: skip
    method, template = case.split(" ")
    build = CASES[case]
    body = build(org) if build else dict(PLAIN.get(case, {}))
    if not build and "json" in body:
        own = {"name": f"By {role}", "code": role[:3].upper()}
        body["json"] = {k: own.get(k, v) for k, v in body["json"].items()}
    return await who.http.request(method, org.path + body.pop("path", template), **body)


def secrets(org: Org) -> set[str]:
    ids = {x["id"] for x in (org.project, org.task, org.label, org.extra, org.view, org.deleted,
                             org.before, org.series, org.file, org.upload)}  # fmt: skip
    return ids | {"Website", '"First"', "Binned", "Gone", "Hidden", '"WEB"', "987654",
                  "hidden-client"}  # fmt: skip


def test_no_endpoint_is_forgotten() -> None:
    words = (
        "project", "task", "import", "bulk", "work", "time", "week", "rate-", "job", "budget",
        "expense", "billing", "comment", "file", "upload", "search", "activity",
        "approval", "portal",
    )  # fmt: skip
    about = {c for c in CASES if any(w in c for w in words)}
    assert about - {"POST /invitations/import"} <= set(ROLE) | set(ELSE) | set(HOURS)


@pytest.mark.parametrize("case", [*ROLE, *ELSE, *HOURS])
async def test_outside_a_private_project(world: World, case: str) -> None:
    org = await world.org("Outside")
    await world.throw_away(org)
    for i, role in enumerate(OUTSIDE):
        r = await call(world, org, case, role)
        assert r.status_code == (ELSE[case][i] if case in ELSE else 404), (role, r.text)
        seen = {s for s in secrets(org) if s in r.text}
        if role == "administrator" and case in NAMES:
            seen -= {"Website", '"WEB"', "Gone", org.project["id"], org.deleted["id"]}
        assert not seen, role


@pytest.mark.parametrize("case", HOURS)
async def test_the_hours_of_others(world: World, case: str) -> None:
    org = await world.org("Hours")
    await world.throw_away(org)
    for role, wanted in zip(INSIDE, HOURS[case], strict=True):
        r = await call(world, org, case, role)
        assert r.status_code == wanted, (role, r.text)
        if wanted == 404:
            assert not {s for s in ("Hidden", "987654", org.time["id"]) if s in r.text}


@pytest.mark.parametrize("case", ROLE)
async def test_on_the_project(world: World, case: str) -> None:
    org = await world.org("Inside")
    await world.throw_away(org)
    first = INSIDE.index(ROLE[case])
    for role in INSIDE[:first]:
        r = await call(world, org, case, role)
        assert r.status_code == 403, (role, r.text)
    for role in INSIDE[first:]:
        r = await call(world, org, case, role)
        # The same call, so after the first one it may meet what that one did
        assert r.status_code not in (401, 403, 500), (role, r.text)
        if role == INSIDE[first]:
            assert r.status_code != 404, r.text
