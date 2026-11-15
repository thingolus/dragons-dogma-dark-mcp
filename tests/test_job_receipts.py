"""Durable receipts left by a previous server. Synthetic fixtures only."""

import asyncio
import os
import subprocess
import sys

from ddda_mcp.common import atomic_json, utc_now
from ddda_mcp.jobs import Jobs


def exited_pid():
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait(timeout=30)
    return process.pid


def receipt(jobs, job_id, state, owner_pid):
    value = {
        "job_id": job_id,
        "kind": "fixture",
        "state": state,
        "owner_pid": owner_pid,
        "created_at": utc_now(),
        "cleanup": "not_started",
    }
    atomic_json(jobs.path(job_id), value)
    return value


def test_queued_receipt_of_an_exited_server_never_ran(config):
    jobs = Jobs(config)
    gone = exited_pid()
    receipt(jobs, "a" * 32, "queued", gone)
    status = jobs.status("a" * 32)
    assert status["state"] == "not_started"
    assert "nothing ran" in status["recovery"]
    listed = {row["job_id"]: row["state"] for row in jobs.recent()["jobs"]}
    assert listed["a" * 32] == "not_started"
    # The durable receipt itself is not rewritten by a status read.
    assert '"state": "queued"' in jobs.path("a" * 32).read_text(encoding="utf-8")


def test_running_or_live_owner_receipts_stay_outcome_unknown(config):
    jobs = Jobs(config)
    gone = exited_pid()
    # The operation may have run: never call this safe to repeat.
    receipt(jobs, "b" * 32, "running", gone)
    # Another live process may still start it.
    receipt(jobs, "c" * 32, "queued", os.getppid())
    # Same process, different Jobs instance: its owner is alive by definition.
    receipt(jobs, "d" * 32, "queued", os.getpid())
    # Unusable owner identity.
    receipt(jobs, "e" * 32, "queued", "unknown")
    for job_id in ("b" * 32, "c" * 32, "d" * 32, "e" * 32):
        assert jobs.status(job_id)["state"] == "outcome_unknown", job_id


def test_own_queued_job_is_reported_as_queued(config):
    async def run():
        jobs = Jobs(config)
        job_id = jobs.submit("fixture", lambda: asyncio.sleep(10))["job_id"]
        assert jobs.status(job_id)["state"] == "queued"
        await jobs.close()
        assert jobs.status(job_id)["state"] == "cancelled"

    asyncio.run(run())
