"""Auto-unlock job.

Implements: JOB-AUTH-001 (expires locks whose duration has passed)
"""


class UnlockJob:
    """Auto-unlock job class."""

    def run(self) -> int:
        return run_unlock_job()


def run_unlock_job() -> int:
    # Dummy fixture: a real job would query locked accounts and unlock them.
    return 0
