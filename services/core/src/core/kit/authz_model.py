"""Who can do what, from the blueprint's two role tables. Anything not listed is refused.

`tests/test_authz.py` holds the same tables as data and checks every cell against OpenFGA.
"""

from typing import Any

PROJECT_ROLES = ("lead", "manager", "contributor", "viewer", "client")
_STAFF = ("lead", "manager", "contributor", "viewer")
_RUNS = ("lead", "manager")
_WORKS = ("lead", "manager", "contributor")

# Action on a project -> roles that hold it
PROJECT_ACTIONS: dict[str, tuple[str, ...]] = {
    # `open_to_org` is a project the whole organization may see
    "can_view_internal": (*_STAFF, "open_to_org"),
    "can_view": (*_STAFF, "open_to_org", "client"),
    "can_create_task": _WORKS,
    "can_edit_any_task": _RUNS,
    # Contributors edit tasks they own or help with; the work module checks which those are
    "can_edit_own_task": _WORKS,
    "can_trash_any_task": _RUNS,
    "can_trash_own_task": _WORKS,
    "can_comment_internal": _WORKS,
    "can_comment": (*_WORKS, "client"),
    "can_log_time": _WORKS,
    "can_approve_time": _RUNS,
    "can_view_budget": _RUNS,
    "can_change_budget": ("lead",),
    "can_share_with_client": _RUNS,
    "can_approve_deliverable": ("client",),
    "can_manage": ("lead",),
}

# Action on an organization -> roles that hold it
ORG_ACTIONS: dict[str, tuple[str, ...]] = {
    "can_own": ("owner",),
    "can_administer": ("owner", "administrator"),
    "can_list_people": ("owner", "administrator", "member"),
    "can_create_project": ("owner", "administrator", "member"),
    "can_view_finance": ("finance",),
    "can_manage_billing": ("owner", "billing"),
    "can_read_audit": ("auditor",),
}


def _any_of(relations: tuple[str, ...]) -> dict[str, Any]:
    children = [{"computedUserset": {"relation": r}} for r in relations]
    return children[0] if len(children) == 1 else {"union": {"child": children}}


def _type(
    name: str, direct: dict[str, list[dict[str, str]]], actions: dict[str, tuple[str, ...]]
) -> dict[str, Any]:
    return {
        "type": name,
        "relations": {r: {"this": {}} for r in direct}
        | {a: _any_of(roles) for a, roles in actions.items()},
        "metadata": {
            "relations": {r: {"directly_related_user_types": kinds} for r, kinds in direct.items()}
        },
    }


USER = [{"type": "user"}]
USER_OR_TEAM = [{"type": "user"}, {"type": "team", "relation": "member"}]

MODEL: dict[str, Any] = {
    "schema_version": "1.1",
    "type_definitions": [
        {"type": "user"},
        _type("team", {"member": USER}, {}),
        _type(
            "organization",
            {
                r: USER
                for r in (
                    "owner", "administrator", "member", "guest", "finance", "billing", "auditor",
                )
            },
            ORG_ACTIONS,
        ),
        _type(
            "project",
            {r: USER_OR_TEAM for r in _STAFF}
            | {
                # Clients are people, never teams, so nobody becomes one by accident
                "client": USER,
                "open_to_org": [{"type": "organization", "relation": "can_list_people"}],
            },
            PROJECT_ACTIONS,
        ),
    ],
}  # fmt: skip
