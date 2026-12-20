"""Atomic, forward-only library upgrades. Historical manuscripts stay append-only."""

import json

from . import archive, pilot
from .workshop import valid_volumes, volume_cards


def _legacy_columns(c):
    if "progress" not in {r[1] for r in c.execute("PRAGMA table_info(books)")}:
        c.execute("ALTER TABLE books ADD COLUMN progress INTEGER DEFAULT 0")
    if "paragraph_end" not in {r[1] for r in c.execute("PRAGMA table_info(feedback)")}:
        c.execute("ALTER TABLE feedback ADD COLUMN paragraph_end INTEGER")


def _local_notes(c):
    # Prior auto-scoped book notes have generalize=1. Retain explicitly scoped preferences.
    c.execute(
        """UPDATE feedback SET scope='version', generalize=0
           WHERE chapter IS NOT NULL AND kind='note' AND scope='book' AND generalize=1"""
    )


STEPS = (("legacy-columns", _legacy_columns), ("local-notes", _local_notes))


def upgrade(c):
    c.execute("""CREATE TABLE IF NOT EXISTS serial_migrations(
        name TEXT PRIMARY KEY, applied TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    applied = {row[0] for row in c.execute("SELECT name FROM serial_migrations")}
    for name, migrate in STEPS:
        if name not in applied:
            migrate(c)
            c.execute("INSERT INTO serial_migrations(name) VALUES(?)", (name,))
    # A derived index can be missing even when a database has already been upgraded.
    archive.backfill(c)


def read_state(row):
    """Project old snapshots into the current shape, including inactive branches."""
    data = json.loads(row["data"])
    bible = data.get("bible")
    if bible:
        if not valid_volumes(bible.get("volumes"), bible["arc"]):
            if row["book"] == "tang" and bible["arc"] == pilot.BIBLE["arc"]:
                bible["volumes"] = pilot.VOLUMES
            else:
                bible["volumes"] = volume_cards(bible)
    return data
