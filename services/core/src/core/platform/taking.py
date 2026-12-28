"""What platform gives to a whole export."""

from core.kit.db import Module
from core.kit.taking import Table, Taking

TAKING = Taking(
    Module.PLATFORM,
    (
        Table("audit_log", "Who did what, in order. Each record's hash covers the one before it",
              "platform.audit_event t",
              ("number=t.seq", "at", "actor_id", "action", "target_kind", "target_id", "ip",
               "device", "detail", "event_id", "previous_hash=encode(t.prev_hash, 'hex')",
               "hash=encode(t.hash, 'hex')"), key=("seq",), people=("actor_id",)),
    ),
    {
        "audit_head": "The last number and hash of the audit log",
        "audit_check": "Our own check of all audit logs",
        "subscription": "What Stripe calls you. The invoices are under Plan",
        "support_access": "When you let support look. The audit log has it too",
        "dashboard_sharing": "What administrators see on their dashboard",
        "closure": "Only of organizations that are gone",
        "whole_export": "The list of exports like this one",
    },
)  # fmt: skip
