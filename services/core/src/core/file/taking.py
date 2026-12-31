"""What file gives to a whole export. The files themselves go in as well."""

from core.kit.db import Module
from core.kit.taking import Table, Taking

TAKING = Taking(
    Module.FILE,
    (
        Table("files", "Files. `purpose` is library or receipt", "file.file t",
              ("id", "project_id", "task_id", "purpose", "name", "created_by", "created_at",
               "changed_at"), people=("created_by",)),
        Table("file_versions", "Every version of them. `path` is where it is in here. Only those"
              " that passed the virus check are in here, and they say `ready`",
              "file.version t JOIN file.file f ON f.org_id = t.org_id AND f.id = t.file_id",
              ("id", "project_id=f.project_id", "file_id", "number", "name", "size", "kind",
               "checksum=encode(t.checksum, 'hex')", "state", "blocked_for", "checked",
               "uploaded_by", "uploaded_at", "shared_at", "shared_by"),
              people=("uploaded_by", "shared_by")),
    ),
    {
        "version.preview": "Small pictures that we drew",
        "version.pages": "Small pictures that we drew",
        "version.next_try": "When the virus check is tried again",
        "version.tries": "When the virus check is tried again",
        "reading": "Text that we read from a version. The file itself is in here",
        "upload": "Files on their way in",
        "doomed": "Files on their way out",
    },
)  # fmt: skip
