"""Background work owned by Personal Tracking.

`server.intel.tasks.register_handlers` imports this module at start-up.
"""

from __future__ import annotations

import sqlite3

from server import jobs
from server.personal import importer, projects, uploads  # projects registers the commit sync handler


def purge_previews(conn: sqlite3.Connection, payload: dict, job) -> dict:
    return {"removed": uploads.purge(conn)}


jobs.register(importer.PURGE_JOB, purge_previews)
jobs.register(uploads.PURGE_JOB, uploads.purge_job)
jobs.register(projects.SYNC_JOB, projects.sync)
