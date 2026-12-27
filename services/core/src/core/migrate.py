"""Brings the database up to this version: python -m core.migrate

A database that is already newer is left alone. That is how one goes back to the version before:
changes to the database only ever add, so the version before works with them.
"""

import sys

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine

from core.kit.config import settings


def migrate(url: str) -> bool:
    """False when it is newer than this program."""
    config = Config("alembic.ini", cmd_opts=None)
    config.cmd_opts = None
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            now = set(MigrationContext.configure(conn).get_current_heads())
    finally:
        engine.dispose()
    known = {r.revision for r in ScriptDirectory.from_config(config).walk_revisions()}
    if not now <= known:
        return False
    command.upgrade(config, "head")
    return True


if __name__ == "__main__":
    if not migrate(settings().owner_database_url):
        print("The database is from a newer version. Left as it is", file=sys.stderr)
