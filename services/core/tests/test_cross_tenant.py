"""Every endpoint, called by someone from Alpha with Beta's identifiers (SEC-1).

A new endpoint without a case here fails `test_every_endpoint_is_covered`.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts

from core.ai.offer import FEATURES
from core.identity import joining
from core.kit.config import settings
from tests.ai_features import TRY_OUT
from tests.test_ai import _stop, _stopped_again, look, switch  # noqa: F401
from tests.world import Org, World, as_template, said

# Endpoints outside any organization, each with the reason it is safe
STRANGER = "needs no account, and names no organization"
OWN = "reaches only the caller's own account"
NOT_TENANT = {
    # Signed by Stripe, and says only which organization to look at: test_plans.py
    "POST /v1/stripe": "signed",
    **dict.fromkeys(
        (
            "POST /v1/auth/sign-up",
            "POST /v1/auth/enrol",
            "POST /v1/auth/enrol/passkey/options",
            "POST /v1/auth/enrol/passkey",
            "POST /v1/auth/enrol/password",
            "POST /v1/auth/enrol/code",
            "POST /v1/auth/enrol/provider",
            "POST /v1/auth/password",
            "POST /v1/auth/second-factor",
            "POST /v1/auth/passkey/options",
            "POST /v1/auth/passkey",
            "POST /v1/auth/refresh",
            "POST /v1/auth/phone-sessions",
            "POST /v1/auth/phone-sessions/refresh",
            "POST /v1/auth/recover",
            "POST /v1/auth/recover/prove",
            "GET /v1/auth/providers",
            "POST /v1/auth/provider/{name}",
            "GET /v1/auth/callback/{name}",
            "POST /v1/auth/sso",
            "GET /v1/auth/callback/sso/{org_id}",
        ),
        STRANGER,
    ),
    **dict.fromkeys(
        (
            "POST /v1/auth/sign-out",
            "POST /v1/auth/phone-codes",
            "PUT /v1/me/push-address",
            "DELETE /v1/me/push-address",
            "PATCH /v1/me",
            "PUT /v1/me/picture",
            "DELETE /v1/me/picture",
            "GET /v1/me/copy",
            "POST /v1/me/deletion",
            "GET /v1/me/methods",
            "DELETE /v1/me/methods/{method_id}",
            "POST /v1/me/passkeys/options",
            "POST /v1/me/passkeys",
            "PUT /v1/me/password",
            "POST /v1/me/app",
            "POST /v1/me/app/confirm",
            "POST /v1/me/second-factor",
            "POST /v1/me/recovery-codes",
            "GET /v1/me/sessions",
            "DELETE /v1/me/sessions/{session_id}",
            "POST /v1/me/sessions/end-others",
        ),
        OWN,
    ),
    "POST /v1/auth/invitation": "needs a signed link; covered in test_joining",
    "POST /v1/me/join/{org_id}": "covered by test_joining_uninvited",
    "POST /v1/auth/sso/{org_id}": "covered by test_who_is_not_there_learns_nothing",
    "POST /v1/orgs": "makes a new one",
    "GET /v1/me": "covered by test_me_lists_only_own_organizations",
    "POST /internal/realtime/authorize": "covered by test_listening_to_another_organization",
    "GET /health": "holds no data",
}

Call = dict[str, Any]
VERSION = {"If-Match": '"1"'}
TIME = {"worked_on": "2026-03-10", "seconds": 3600}


def picked(o: Org) -> dict[str, Any]:
    return {"tasks": [{"id": o.task["id"], "version": 2}]}


def on(path: str, **call: Any) -> Call:
    return {"path": path, **call}


# Given the organization whose records to name, the call to make under /v1/orgs/{org_id}.
# None: the endpoint names no record, so only the organization in the path can be foreign.
CASES: dict[str, Callable[[Org], Call] | None] = {
    "GET ": None,
    "PATCH ": None,
    "GET /members": None,
    "GET /people": None,
    # Leaves out whoever is not here: test_pictures.py
    "GET /pictures": None,
    "PATCH /members/{user_id}": lambda o: on(
        f"/members/{o.member.id}", json={"extras": ["billing"]}, headers=VERSION
    ),
    "DELETE /members/{user_id}": lambda o: on(f"/members/{o.member.id}"),
    "POST /members/{user_id}/reset": lambda o: on(f"/members/{o.member.id}/reset"),
    "POST /members/{user_id}/unlock": lambda o: on(f"/members/{o.member.id}/unlock"),
    "POST /ownership": lambda o: on("/ownership", json={"user_id": str(o.member.id)}),
    "GET /invitations": None,
    "POST /invitations": None,
    "POST /invitations/import": None,
    "POST /invitations/{invitation_id}/resend": lambda o: on(f"/invitations/{o.invitation}/resend"),
    "DELETE /invitations/{invitation_id}": lambda o: on(f"/invitations/{o.invitation}"),
    "GET /domains": None,
    "POST /domains": None,
    "POST /domains/{domain_id}/verify": lambda o: on(f"/domains/{o.domain}/verify"),
    "PATCH /domains/{domain_id}": lambda o: on(
        f"/domains/{o.domain}", json={"joining": "off"}, headers=VERSION
    ),
    "DELETE /domains/{domain_id}": lambda o: on(f"/domains/{o.domain}"),
    "GET /single-sign-on": None,
    "PUT /single-sign-on": None,
    "PUT /single-sign-on/saml": None,
    "PATCH /single-sign-on": None,
    "DELETE /single-sign-on": None,
    "POST /single-sign-on/test": None,
    "POST /closing": None,
    "DELETE /closing": None,
    "GET /support-access": None,
    "POST /support-access": None,
    "DELETE /support-access": None,
    "GET /exports": None,
    "POST /exports": None,
    "POST /exports/{export_id}/link": lambda o: on(f"/exports/{o.whole}/link"),
    "DELETE /exports/{export_id}": lambda o: on(f"/exports/{o.whole}"),
    "GET /join-requests": None,
    "POST /join-requests/{request_id}/decide": lambda o: on(
        f"/join-requests/{o.request}/decide", json={"approve": True}
    ),
    "GET /audit-events": None,
    "POST /audit-events/export": None,
    "GET /projects": None,
    "POST /projects": None,
    "GET /projects/{project_id}": lambda o: on(f"/projects/{o.project['id']}"),
    "GET /api-keys": None,
    "POST /api-keys": None,
    "DELETE /api-keys/{key_id}": lambda o: on(f"/api-keys/{o.key_id}"),
    "GET /teams": None,
    # A stranger put into a team is refused: test_teams.py
    "POST /teams": None,
    "PATCH /teams/{team_id}": lambda o: on(
        f"/teams/{o.team['id']}", json={"name": "Taken over"}, headers=VERSION
    ),
    "DELETE /teams/{team_id}": lambda o: on(f"/teams/{o.team['id']}"),
    "GET /clients": None,
    "POST /clients": None,
    "GET /clients/{client_id}": lambda o: on(f"/clients/{o.client['id']}"),
    "PATCH /clients/{client_id}": lambda o: on(
        f"/clients/{o.client['id']}", json={"name": "Taken over"}, headers=VERSION
    ),
    "DELETE /clients/{client_id}": lambda o: on(f"/clients/{o.client['id']}"),
    "PATCH /projects/{project_id}": lambda o: on(
        f"/projects/{o.project['id']}", json={"name": "Taken over"}, headers={"If-Match": '"5"'}
    ),
    "GET /projects/{project_id}/updates": lambda o: on(f"/projects/{o.project['id']}/updates"),
    "POST /projects/{project_id}/updates": lambda o: on(
        f"/projects/{o.project['id']}/updates", json={"health": "at_risk", "reason": "Intruder"}
    ),
    "POST /projects/{project_id}/labels": lambda o: on(
        f"/projects/{o.project['id']}/labels", json={"name": "Intruder"}
    ),
    "PUT /projects/{project_id}/labels/{label_id}": lambda o: on(
        f"/projects/{o.project['id']}/labels/{o.label['id']}", json={"name": "Taken over"}
    ),
    "DELETE /projects/{project_id}/labels/{label_id}": lambda o: on(
        f"/projects/{o.project['id']}/labels/{o.label['id']}"
    ),
    "POST /projects/{project_id}/fields": lambda o: on(
        f"/projects/{o.project['id']}/fields", json={"name": "Intruder", "kind": "text"}
    ),
    "PUT /projects/{project_id}/fields/{field_id}": lambda o: on(
        f"/projects/{o.project['id']}/fields/{o.extra['id']}",
        json={"name": "Taken over"},
        headers=VERSION,
    ),
    "DELETE /projects/{project_id}/fields/{field_id}": lambda o: on(
        f"/projects/{o.project['id']}/fields/{o.extra['id']}"
    ),
    "GET /matching-tasks": lambda o: on(
        "/matching-tasks", params={"project_id": o.project["id"], "today": "2026-03-09"}
    ),
    "GET /projects/{project_id}/views": lambda o: on(f"/projects/{o.project['id']}/views"),
    "POST /projects/{project_id}/views": lambda o: on(
        f"/projects/{o.project['id']}/views", json={"name": "Intruder", "settings": {}}
    ),
    "PUT /projects/{project_id}/views/{view_id}": lambda o: on(
        f"/projects/{o.project['id']}/views/{o.view['id']}",
        json={"name": "Taken over", "shared": True, "settings": {}},
        headers=VERSION,
    ),
    "DELETE /projects/{project_id}/views/{view_id}": lambda o: on(
        f"/projects/{o.project['id']}/views/{o.view['id']}"
    ),
    "POST /imports/check": lambda o: on(
        "/imports/check", json={"csv": "Title\nImported", "project_id": o.project["id"]}
    ),
    "POST /imports": lambda o: on(
        "/imports", json={"csv": "Title\nImported", "project_id": o.project["id"], "plan": "none"}
    ),
    "POST /projects/{project_id}/bulk-edit": lambda o: on(
        f"/projects/{o.project['id']}/bulk-edit", json=picked(o) | {"values": {"priority": 1}}
    ),
    "POST /projects/{project_id}/bulk-trash": lambda o: on(
        f"/projects/{o.project['id']}/bulk-trash", json=picked(o)
    ),
    "POST /projects/{project_id}/bulk-fit": lambda o: on(
        f"/projects/{o.project['id']}/bulk-fit",
        json={"task_ids": [o.task["id"]], "to_project_id": o.project["id"]},
    ),
    "POST /projects/{project_id}/bulk-move": lambda o: on(
        f"/projects/{o.project['id']}/bulk-move",
        json=picked(o) | {"to_project_id": o.project["id"]},
    ),
    "POST /projects/{project_id}/bulk-copy": lambda o: on(
        f"/projects/{o.project['id']}/bulk-copy",
        json=picked(o) | {"to_project_id": o.project["id"]},
    ),
    "GET /projects/{project_id}/bulk-changes": lambda o: on(
        f"/projects/{o.project['id']}/bulk-changes"
    ),
    "POST /bulk-changes/{change_id}/undo": lambda o: on(f"/bulk-changes/{o.bulk['id']}/undo"),
    "POST /projects/{project_id}/archive": lambda o: on(f"/projects/{o.project['id']}/archive"),
    "POST /projects/{project_id}/unarchive": lambda o: on(f"/projects/{o.project['id']}/unarchive"),
    "DELETE /projects/{project_id}": lambda o: on(f"/projects/{o.project['id']}"),
    "GET /deleted-projects": None,
    "POST /projects/{project_id}/restore": lambda o: on(f"/projects/{o.deleted['id']}/restore"),
    "POST /projects/{project_id}/export": lambda o: on(f"/projects/{o.project['id']}/export"),
    "GET /projects/{project_id}/trash": lambda o: on(f"/projects/{o.project['id']}/trash"),
    "DELETE /tasks/{task_id}": lambda o: on(f"/tasks/{o.task['id']}"),
    "POST /tasks/{task_id}/restore": lambda o: on(f"/tasks/{o.trashed['id']}/restore"),
    "POST /projects/{project_id}/statuses": lambda o: on(
        f"/projects/{o.project['id']}/statuses", json={"name": "Intruder", "category": "ready"}
    ),
    "PUT /projects/{project_id}/statuses/order": lambda o: on(
        f"/projects/{o.project['id']}/statuses/order",
        json={"ids": [s["id"] for s in reversed(o.project["statuses"])]},
    ),
    "PUT /projects/{project_id}/statuses/{status_id}": lambda o: on(
        f"/projects/{o.project['id']}/statuses/{o.project['statuses'][1]['id']}",
        json={"name": "Taken over"},
    ),
    "DELETE /projects/{project_id}/statuses/{status_id}": lambda o: on(
        f"/projects/{o.project['id']}/statuses/{o.project['statuses'][1]['id']}"
    ),
    "PUT /tasks/{task_id}/dependencies/{before_id}": lambda o: on(
        f"/tasks/{o.task['id']}/dependencies/{o.before['id']}", json={"kind": "SS"}
    ),
    "DELETE /tasks/{task_id}/dependencies/{before_id}": lambda o: on(
        f"/tasks/{o.task['id']}/dependencies/{o.before['id']}"
    ),
    "GET /projects/{project_id}/summary": lambda o: on(
        f"/projects/{o.project['id']}/summary?today=2026-01-01"
    ),
    "GET /projects/{project_id}/plan": lambda o: on(f"/projects/{o.project['id']}/plan"),
    "POST /projects/{project_id}/schedule:preview": lambda o: on(
        f"/projects/{o.project['id']}/schedule:preview", json={"moves": []}
    ),
    "POST /projects/{project_id}/schedule": lambda o: on(
        f"/projects/{o.project['id']}/schedule", json={"moves": [], "token": "none"}
    ),
    "POST /projects/{project_id}/baselines": lambda o: on(f"/projects/{o.project['id']}/baselines"),
    "GET /calendars": None,
    "POST /calendars": None,
    "PUT /calendars/{calendar_id}": lambda o: on(
        f"/calendars/{o.calendar['id']}",
        json={"name": "Taken over", "weekdays": [6]},
        headers=VERSION,
    ),
    "DELETE /calendars/{calendar_id}": lambda o: on(f"/calendars/{o.calendar['id']}"),
    "PUT /tasks/{task_id}/repeat": lambda o: on(
        f"/tasks/{o.series['id']}/repeat", json={"unit": "day"}
    ),
    "DELETE /tasks/{task_id}/repeat": lambda o: on(f"/tasks/{o.series['id']}/repeat"),
    "GET /starters": None,
    "GET /starters/{key}": None,
    "GET /templates": None,
    "POST /templates": lambda o: on("/templates", json={"name": "Taken over"} | as_template(o)),
    "GET /templates/{template_id}": lambda o: on(f"/templates/{o.template['id']}"),
    "PUT /templates/{template_id}": lambda o: on(
        f"/templates/{o.template['id']}", json={"name": "Taken over"}, headers=VERSION
    ),
    "DELETE /templates/{template_id}": lambda o: on(f"/templates/{o.template['id']}"),
    "POST /templates/{template_id}/versions": lambda o: on(
        f"/templates/{o.template['id']}/versions", json=as_template(o)
    ),
    "GET /projects/{project_id}/outline": lambda o: on(f"/projects/{o.project['id']}/outline"),
    "GET /holiday-countries": None,
    "GET /public-holidays": None,
    "GET /members/{user_id}/time-off": lambda o: on(f"/members/{o.member.id}/time-off"),
    "POST /members/{user_id}/time-off": lambda o: on(
        f"/members/{o.member.id}/time-off", json={"first_on": "2026-05-01", "last_on": "2026-05-02"}
    ),
    "DELETE /time-off/{time_off_id}": lambda o: on(f"/time-off/{o.away['id']}"),
    "GET /closed-projects": None,
    "GET /my-work": None,
    "GET /recent-activity": None,
    "GET /search/projects": None,
    "GET /search/tasks": None,
    "GET /search/comments": None,
    "GET /members/{user_id}/open-tasks": lambda o: on(f"/members/{o.member.id}/open-tasks"),
    "GET /projects/{project_id}/members": lambda o: on(f"/projects/{o.project['id']}/members"),
    "POST /projects/{project_id}/members": lambda o: on(
        f"/projects/{o.project['id']}/members", json={"id": str(o.member.id), "role": "lead"}
    ),
    "PATCH /projects/{project_id}/members/{principal_id}": lambda o: on(
        f"/projects/{o.project['id']}/members/{o.viewer.id}",
        json={"role": "manager"},
        headers=VERSION,
    ),
    "DELETE /projects/{project_id}/members/{principal_id}": lambda o: on(
        f"/projects/{o.project['id']}/members/{o.viewer.id}"
    ),
    "GET /projects/{project_id}/clients": lambda o: on(f"/projects/{o.project['id']}/clients"),
    "POST /projects/{project_id}/clients": lambda o: on(
        f"/projects/{o.project['id']}/clients", json={"email": "intruder@example.test"}
    ),
    "DELETE /projects/{project_id}/clients/invitations/{invitation_id}": lambda o: on(
        f"/projects/{o.project['id']}/clients/invitations/{o.guest['id']}"
    ),
    "POST /projects/{project_id}/take-access": lambda o: on(
        f"/projects/{o.project['id']}/take-access"
    ),
    "GET /tasks": lambda o: on("/tasks", params={"project_id": o.project["id"]}),
    "POST /tasks": lambda o: on(
        "/tasks", json={"project_id": o.project["id"], "title": "Intruder"}
    ),
    "GET /tasks/{task_id}": lambda o: on(f"/tasks/{o.task['id']}"),
    "GET /tasks/{task_id}/history": lambda o: on(f"/tasks/{o.task['id']}/history"),
    "PATCH /tasks/{task_id}": lambda o: on(
        f"/tasks/{o.task['id']}", json={"title": "Changed by an intruder"}, headers=VERSION
    ),
    # Task and project of others are refused in the body too: test_time.py
    "GET /time-entries": None,
    "POST /time-entries": lambda o: on(
        "/time-entries", json=TIME | {"project_id": o.project["id"]}
    ),
    "PATCH /time-entries/{entry_id}": lambda o: on(
        f"/time-entries/{o.time['id']}", json={"seconds": 60}, headers=VERSION
    ),
    "DELETE /time-entries/{entry_id}": lambda o: on(f"/time-entries/{o.time['id']}"),
    "POST /time-entries/{entry_id}/correct": lambda o: on(
        f"/time-entries/{o.time['id']}/correct",
        json={"seconds": 0, "billable": True, "note": "Intruder"},
    ),
    "GET /timer": None,
    "POST /timer": lambda o: on(
        "/timer", json={"project_id": o.project["id"], "today": "2026-03-10"}
    ),
    "PATCH /timer": None,
    "POST /timer/stop": None,
    "DELETE /timer": None,
    "GET /weeks/{week_on}": None,
    "POST /weeks/{week_on}/submit": None,
    "POST /weeks/{week_on}/withdraw": None,
    "GET /timesheets": None,
    "GET /timesheets/{sheet_id}": lambda o: on(f"/timesheets/{o.sheet['id']}"),
    "POST /timesheets/{sheet_id}/approve": lambda o: on(
        f"/timesheets/{o.sheet['id']}/approve", headers=VERSION
    ),
    "POST /timesheets/{sheet_id}/return": lambda o: on(
        f"/timesheets/{o.sheet['id']}/return", json={"reason": "Intruder"}, headers=VERSION
    ),
    "GET /job-roles": None,
    "POST /job-roles": None,
    "PUT /job-roles/{role_id}": lambda o: on(
        f"/job-roles/{o.job_role['id']}", json={"name": "Taken over"}, headers=VERSION
    ),
    "DELETE /job-roles/{role_id}": lambda o: on(f"/job-roles/{o.job_role['id']}"),
    "PUT /members/{user_id}/job-roles": lambda o: on(
        f"/members/{o.member.id}/job-roles", json={"roles": []}
    ),
    "GET /rate-cards": None,
    # A client of others is refused in the body too: test_money.py
    "POST /rate-cards": lambda o: on(
        "/rate-cards", json={"project_id": o.project["id"], "currency": "EUR", "rates": []}
    ),
    "PUT /rate-cards/{card_id}": lambda o: on(
        f"/rate-cards/{o.card['id']}", json={"rates": []}, headers=VERSION
    ),
    "DELETE /rate-cards/{card_id}": lambda o: on(f"/rate-cards/{o.card['id']}"),
    "GET /projects/{project_id}/rates": lambda o: on(f"/projects/{o.project['id']}/rates"),
    "GET /projects/{project_id}/budget": lambda o: on(f"/projects/{o.project['id']}/budget"),
    "PUT /projects/{project_id}/budget": lambda o: on(
        f"/projects/{o.project['id']}/budget",
        json={"kind": "fixed_price", "currency": "EUR"},
        headers={"If-Match": '"0"'},
    ),
    "GET /expenses": lambda o: on("/expenses", params={"project_id": o.project["id"]}),
    "POST /expenses": lambda o: on(
        "/expenses",
        json={
            "project_id": o.project["id"],
            "spent_on": "2026-03-05",
            "description": "Intruder",
            "amount_minor": 1,
            "currency": "EUR",
        },
    ),
    "GET /comments": lambda o: on("/comments", params={"task_id": o.task["id"]}),
    "POST /comments": lambda o: on(
        "/comments", json={"task_id": o.task["id"], "body": said("Intruder")}
    ),
    "PATCH /comments/{comment_id}": lambda o: on(
        f"/comments/{o.comment['id']}", json={"body": said("Taken over")}, headers=VERSION
    ),
    "DELETE /comments/{comment_id}": lambda o: on(f"/comments/{o.comment['id']}"),
    "GET /comments/{comment_id}/versions": lambda o: on(f"/comments/{o.comment['id']}/versions"),
    "GET /projects/{project_id}/activity": lambda o: on(f"/projects/{o.project['id']}/activity"),
    "POST /uploads": lambda o: on(
        "/uploads", json={"file_id": o.file["id"], "name": "Taken over.txt", "size": 1}
    ),
    "GET /uploads/{upload_id}": lambda o: on(f"/uploads/{o.upload['id']}"),
    "POST /uploads/{upload_id}/complete": lambda o: on(f"/uploads/{o.upload['id']}/complete"),
    "DELETE /uploads/{upload_id}": lambda o: on(f"/uploads/{o.upload['id']}"),
    "GET /files": lambda o: on("/files", params={"project_id": o.project["id"]}),
    "GET /files/{file_id}": lambda o: on(f"/files/{o.file['id']}"),
    "GET /files/{file_id}/versions": lambda o: on(f"/files/{o.file['id']}/versions"),
    "POST /files/{file_id}/versions/{number}/share": lambda o: on(
        f"/files/{o.file['id']}/versions/1/share"
    ),
    "POST /files/{file_id}/versions/{number}/unshare": lambda o: on(
        f"/files/{o.file['id']}/versions/1/unshare"
    ),
    "GET /projects/{project_id}/approvals": lambda o: on(f"/projects/{o.project['id']}/approvals"),
    "POST /approvals": lambda o: on("/approvals", json={"task_id": o.approval["about_id"]}),
    "POST /approvals/{approval_id}/withdraw": lambda o: on(
        f"/approvals/{o.approval['id']}/withdraw"
    ),
    "GET /portal/projects": None,
    "GET /portal/projects/{project_id}": lambda o: on(f"/portal/projects/{o.project['id']}"),
    "POST /portal/approvals/{approval_id}/decide": lambda o: on(
        f"/portal/approvals/{o.approval['id']}/decide", json={"round": 1, "decision": "approved"}
    ),
    "GET /portal/projects/{project_id}/files/{file_id}/versions/{number}/link": lambda o: on(
        f"/portal/projects/{o.project['id']}/files/{o.shown['id']}/versions/1/link"
    ),
    "GET /portal/projects/{project_id}/files/{file_id}/versions/{number}/pictures": lambda o: on(
        f"/portal/projects/{o.project['id']}/files/{o.shown['id']}/versions/1/pictures"
    ),
    "GET /portal/projects/{project_id}/comments": lambda o: on(
        f"/portal/projects/{o.project['id']}/comments"
    ),
    "POST /portal/projects/{project_id}/comments": lambda o: on(
        f"/portal/projects/{o.project['id']}/comments", json={"body": said("Intruder")}
    ),
    "PATCH /portal/projects/{project_id}/comments/{comment_id}": lambda o: on(
        f"/portal/projects/{o.project['id']}/comments/{o.asked['id']}",
        json={"body": said("Taken over")},
        headers=VERSION,
    ),
    "DELETE /portal/projects/{project_id}/comments/{comment_id}": lambda o: on(
        f"/portal/projects/{o.project['id']}/comments/{o.asked['id']}"
    ),
    "GET /files/{file_id}/versions/{number}/link": lambda o: on(
        f"/files/{o.file['id']}/versions/1/link"
    ),
    "GET /files/{file_id}/versions/{number}/pictures": lambda o: on(
        f"/files/{o.file['id']}/versions/1/pictures"
    ),
    "PATCH /files/{file_id}": lambda o: on(
        f"/files/{o.file['id']}",
        json={"name": "Taken over.txt"},
        headers={"If-Match": f'"{o.file["version"] + 1}"'},
    ),
    "DELETE /files/{file_id}": lambda o: on(f"/files/{o.file['id']}"),
    "PATCH /expenses/{expense_id}": lambda o: on(
        f"/expenses/{o.expense['id']}", json={"amount_minor": 2}, headers=VERSION
    ),
    "DELETE /expenses/{expense_id}": lambda o: on(f"/expenses/{o.expense['id']}"),
    "POST /expenses/{expense_id}/approve": lambda o: on(
        f"/expenses/{o.expense['id']}/approve", headers=VERSION
    ),
    "POST /expenses/{expense_id}/reopen": lambda o: on(
        f"/expenses/{o.expense['id']}/reopen", headers=VERSION
    ),
    "GET /notifications": None,
    "GET /notifications/unread-count": None,
    # Changes only their own, whatever it names: covered by test_nobody_reads_anothers_notices
    "POST /notifications/read": None,
    "GET /notification-preferences": None,
    "PATCH /notification-preferences": None,
    "PUT /notification-preferences/projects/{project_id}": lambda o: on(
        f"/notification-preferences/projects/{o.project['id']}", json={}
    ),
    "DELETE /notification-preferences/projects/{project_id}": lambda o: on(
        f"/notification-preferences/projects/{o.project['id']}"
    ),
    "GET /dashboard": None,
    "GET /dashboard/money": None,
    "GET /dashboard/sharing": None,
    "PATCH /dashboard/sharing": None,
    "GET /ai/setting": None,
    "PATCH /ai/setting": None,
    "GET /ai/connections": None,
    "POST /ai/connections": None,
    "POST /ai/connections/{connection_id}/test": lambda o: on(
        f"/ai/connections/{o.connection}/test"
    ),
    "POST /ai/connections/{connection_id}/use": lambda o: on(f"/ai/connections/{o.connection}/use"),
    "GET /ai/usage": None,
    "DELETE /ai/records": None,
    "POST /ai/runs": lambda o: {"json": {"feature": "try_out", "project_id": o.project["id"]}},
    "GET /ai/runs": lambda o: {"params": {"project_id": o.project["id"]}},
    "GET /ai/runs/{run_id}/facts": lambda o: on(f"/ai/runs/{o.ai_run}/facts"),
    "GET /ai/runs/{run_id}": lambda o: on(f"/ai/runs/{o.ai_run}"),
    "POST /ai/runs/{run_id}/stop": lambda o: on(f"/ai/runs/{o.ai_run}/stop"),
    "GET /ai/proposals/{proposal_id}": lambda o: on(f"/ai/proposals/{o.ai_proposal}"),
    "POST /ai/proposals/{proposal_id}/take": lambda o: on(f"/ai/proposals/{o.ai_proposal}/take"),
    "POST /ai/proposals/{proposal_id}/refuse": lambda o: on(
        f"/ai/proposals/{o.ai_proposal}/refuse", json={"reason": "wrong"}
    ),
    "DELETE /ai/connections/{connection_id}": lambda o: on(f"/ai/connections/{o.connection}"),
    "GET /plan": None,
    "PUT /plan": None,
    "GET /plan/offers": None,
    "POST /plan/payment": None,
    "POST /plan/payment/check": None,
    "POST /plan/cancel": None,
    "POST /plan/keep": None,
    "POST /plan/invoices": None,
    "GET /billing": None,
    "GET /exports/billing": None,
    "POST /exports/billing": lambda o: on(
        "/exports/billing", json={"project_ids": [o.project["id"]], "through_on": "2026-03-31"}
    ),
    "GET /exports/billing/{export_id}/csv": lambda o: on(f"/exports/billing/{o.export['id']}/csv"),
    "POST /exports/billing/{export_id}/cancel": lambda o: on(
        f"/exports/billing/{o.export['id']}/cancel"
    ),
}
BUY = {"json": {"plan": "team", "every": "month"}}
PLAIN: dict[str, Call] = {
    "GET /dashboard": {"params": {"today": datetime.now(UTC).date().isoformat()}},
    "GET /dashboard/money": {"params": {"today": datetime.now(UTC).date().isoformat()}},
    "PATCH /dashboard/sharing": {"json": {"hours": True}, "headers": {"If-Match": '"0"'}},
    "POST /ai/connections": {"json": {"speaks": "openai", "model": "m", "key": "k"}},
    "PATCH /ai/setting": {"json": {"on": False}, "headers": {"If-Match": '"0"'}},
    "GET /pictures": {"params": {"ids": "0198c0de-0000-7000-8000-000000000001"}},
    "PUT /plan": BUY,
    "POST /plan/payment": BUY,
    # What the other organization has too
    "GET /search/projects": {"params": {"q": "web"}},
    "GET /search/tasks": {"params": {"q": "hidden"}},
    "GET /search/comments": {"params": {"q": "hidden"}},
    "POST /notifications/read": {"json": {"ids": []}},
    "PATCH /notification-preferences": {
        "json": {"zone": "Europe/Oslo"},
        "headers": {"If-Match": '"0"'},
    },
    "POST /support-access": {"json": {"hours": 1}},
    "POST /closing": {"json": {"name": "Not its name"}},
    "POST /job-roles": {"json": {"name": "Intruder"}},
    "GET /billing": {"params": {"through_on": "2026-03-31"}},
    "PATCH /timer": {"json": {"billable": False}, "headers": VERSION},
    "POST /timer/stop": {"json": {}},
    "GET /starters/{key}": {"path": "/starters/advice"},
    "GET /weeks/{week_on}": {"path": "/weeks/2026-03-09"},
    "POST /weeks/{week_on}/submit": {"path": "/weeks/2026-03-09/submit"},
    "POST /weeks/{week_on}/withdraw": {"path": "/weeks/2026-03-02/withdraw"},
    "PATCH ": {"json": {"name": "Intruder"}, "headers": VERSION},
    "POST /clients": {"json": {"name": "Intruders", "currency": "EUR"}},
    "POST /api-keys": {"json": {"name": "Intruder", "days": 1}},
    "POST /teams": {"json": {"name": "Intruders"}},
    "POST /projects": {"json": {"name": "Intruder", "code": "BAD"}},
    "POST /invitations": {"json": {"email": "intruder@example.test"}},
    "POST /invitations/import": {"json": {"csv": "intruder2@example.test"}},
    "POST /domains": {"json": {"name": "intruder.test"}},
    "PUT /single-sign-on": {
        "json": {"issuer": "https://intruder.test", "client_id": "x", "client_secret": "x"},
        "headers": VERSION,
    },
    "PUT /single-sign-on/saml": {"json": {"metadata": "<x/>"}, "headers": VERSION},
    "PATCH /single-sign-on": {"json": {"adds_people": False}, "headers": VERSION},
    "POST /audit-events/export": {"json": {}},
    "POST /calendars": {"json": {"name": "Intruders", "weekdays": [0]}},
    "GET /public-holidays": {"params": {"country": "GB", "year": 2027}},
}
# Refused for the owner too, but for a reason that shows they reached the record
REACHED = {
    "POST /approvals": "already_asked",
    "POST /support-access": "already_allowed",
    # Both work in test_closing.py
    "POST /closing": "wrong_name",
    "DELETE /closing": "not_closing",
    # Only clients act in the portal
    "POST /portal/approvals/{approval_id}/decide": "not_allowed",
    "POST /portal/projects/{project_id}/comments": "not_allowed",
    "PATCH /portal/projects/{project_id}/comments/{comment_id}": "not_allowed",
    "DELETE /portal/projects/{project_id}/comments/{comment_id}": "not_allowed",
    "POST /uploads/{upload_id}/complete": "parts_missing",
    "POST /exports/billing": "nothing_to_bill",
    # The tests that buy have a payment service: test_plans.py
    # Nobody answers at those addresses: test_sso.py
    "PUT /single-sign-on": "sso_not_found",
    "PUT /single-sign-on/saml": "sso_needs_domain",
    "POST /single-sign-on/test": "provider_failed",
    "PUT /plan": "nothing_sold",
    "GET /plan/offers": "nothing_sold",
    "POST /plan/payment": "nothing_sold",
    "POST /plan/payment/check": "nothing_sold",
    "POST /plan/cancel": "nothing_sold",
    "POST /plan/keep": "nothing_sold",
    "POST /plan/invoices": "nothing_sold",
    "POST /expenses": "no_currency",
    "POST /time-entries/{entry_id}/correct": "not_approved",
    "POST /members/{user_id}/unlock": "not_locked",
    "POST /projects/{project_id}/take-access": "already_there",
    "POST /projects/{project_id}/bulk-move": "same_project",
    "POST /imports": "changed_since_check",
    "POST /projects/{project_id}/schedule": "changed_since_preview",
}
ORG = "/v1/orgs/{org_id}"
# These are about something that only `throw_away` makes
THROWN = (
    "restore", "undo", "dependencies", "repeat", "{role_id}", "{card_id}", "{expense_id}",
    "{export_id}", "{approval_id}", "/approvals", "{invitation_id}", "/portal/", "{key_id}",
    "/single-sign-on", "/support-access", "{connection_id}", "/ai/runs",
    "/ai/proposals",
)  # fmt: skip


async def _with_ai(case: str, org: Org) -> None:
    """While it is off, a request gets no further than that."""
    if "/ai/" in case and "/setting" not in case:
        _stop(org)
        now = await look(org)
        if not now["on"]:
            await switch(org, now["version"], True)


@pytest.fixture(autouse=True)
async def _something_thrown_away(world: World) -> None:
    if not hasattr(world.b, "trashed"):
        await world.throw_away(world.b)


@pytest.fixture(autouse=True)
def _something_to_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(FEATURES, TRY_OUT.name, TRY_OUT)


@pytest.fixture(autouse=True)
def _dns(monkeypatch: pytest.MonkeyPatch) -> None:
    async def there(name: str, domain_id: object) -> bool:
        return True

    monkeypatch.setattr(joining, "has_record", there)


def endpoints(app: FastAPI) -> set[str]:
    return {
        f"{method} {route.path}"
        for route in iter_route_contexts(app.routes)
        if isinstance(route.original_route, APIRoute)
        for method in route.methods or ()
    }


def test_every_endpoint_is_covered(world: World) -> None:
    covered = set(NOT_TENANT) | {c.replace(" ", f" {ORG}", 1) for c in CASES}
    assert endpoints(world.app) == covered


async def send(world: World, case: str, call: Call, path_org: Org) -> int:
    method, template = case.split(" ")
    path = call.pop("path", template)
    r = await world.a.owner.http.request(method, path_org.path + path, **call)
    assert str(world.b.task["title"]) not in r.text or r.status_code == 404
    return r.status_code


@pytest.mark.parametrize("case", CASES)
async def test_another_organization_in_the_path(world: World, case: str) -> None:
    build = CASES[case]
    call = build(world.b) if build else dict(PLAIN.get(case, {}))
    assert await send(world, case, call, world.b) == 404


@pytest.mark.parametrize("case", [c for c, build in CASES.items() if build])
async def test_own_organization_with_anothers_record(world: World, case: str) -> None:
    await _with_ai(case, world.a)
    build = CASES[case]
    assert build
    assert await send(world, case, build(world.b), world.a) == 404


@pytest.mark.parametrize("case", CASES)
async def test_the_same_calls_work_for_the_owner(world: World, case: str) -> None:
    """Without this, a broken endpoint that always answers 404 would look safe."""
    fresh = await world.org("Gamma")
    if any(w in case for w in THROWN):
        await world.throw_away(fresh)
    await _with_ai(case, fresh)
    method, template = case.split(" ")
    build = CASES[case]
    call = build(fresh) if build else dict(PLAIN.get(case, {}))
    path = call.pop("path", template)
    r = await fresh.owner.http.request(method, fresh.path + path, **call)
    if case in REACHED:
        assert r.json()["code"] == REACHED[case]
    else:
        assert r.status_code in (200, 201, 202, 204), r.text


async def test_making_a_project_from_what_another_organization_has(world: World) -> None:
    async def make(**source: Any) -> httpx.Response:
        body = {"name": "Theirs", "code": "THEIRS", **source}
        return await world.a.owner.http.post(f"{world.a.path}/projects", json=body)

    r = await make(copy_of=world.b.project["id"])
    assert r.status_code == 404
    r = await make(template_version_id=world.b.template["newest"]["id"])
    assert (r.status_code, r.json()["code"]) == (422, "unknown_template")
    # Their project, as a template of mine, or as a new version of mine
    for path in ("templates", f"templates/{world.a.template['id']}/versions"):
        body = {"project_id": world.b.project["id"]}
        body |= {"name": "Theirs"} if path == "templates" else {}
        r = await world.a.owner.http.post(f"{world.a.path}/{path}", json=body)
        assert r.status_code == 404, r.text


async def test_nothing_changed_in_the_other_organization(world: World) -> None:
    r = await world.b.owner.http.get(f"{world.b.path}/tasks/{world.b.task['id']}")
    assert r.json() == world.b.task


async def test_me_lists_only_own_organizations(world: World) -> None:
    r = await world.a.owner.http.get("/v1/me")
    assert [o["id"] for o in r.json()["organizations"]] == [str(world.a.id)]


async def test_listening_to_another_organization(world: World) -> None:
    async def ask(org: Org, project: Org, secret: str = settings().realtime_secret) -> int:
        r = await world.a.owner.http.post(
            "/internal/realtime/authorize",
            headers={"X-Realtime-Secret": secret},
            json={
                "access": world.a.owner.http.cookies["access"],
                "org_id": str(org.id),
                "project_id": project.project["id"],
            },
        )
        return r.status_code

    assert await ask(world.a, world.a) == 200
    assert await ask(world.b, world.b) == 404
    assert await ask(world.a, world.b) == 404
    assert await ask(world.a, world.a, secret="guess") == 403


async def test_joining_uninvited(world: World) -> None:
    r = await world.a.owner.http.post(f"/v1/me/join/{world.b.id}")
    assert r.status_code == 404
