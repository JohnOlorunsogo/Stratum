"""What collaboration gives to a whole export."""

from core.kit.db import Module
from core.kit.taking import Table, Taking

TAKING = Taking(
    Module.COLLABORATION,
    (
        Table("comments", "Comments. `audience` says whether clients see them",
              "collaboration.comment t",
              ("id", "project_id", "about", "about_id", "reply_to", "audience", "body",
               "author_id", "created_at", "edited_at", "deleted_at"),
              where="t.deleted_at IS NULL", people=("author_id",), rich=("body",)),
        Table("approvals", "What clients were asked to approve", "collaboration.approval t",
              ("id", "project_id", "about", "about_id", "created_at")),
        Table("approval_rounds", "Each time they were asked, and what they said",
              "collaboration.approval_round t",
              ("approval_id", "number", "file_version", "title", "due_on", "note", "wanted_by",
               "asked_by", "asked_at", "state", "decided_by", "decided_name", "decided_at",
               "reason"), key=("approval_id", "number"), people=("asked_by", "decided_by")),
    ),
    {
        "activity": "A list for the screen, made from the task history and the audit log",
        "comment_version": "What people took out of their comments",
    },
)  # fmt: skip
