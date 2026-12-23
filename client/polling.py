from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from .api_client import PdfPostApiClient, PdfPostApiError

TERMINAL_JOB_STATUSES = frozenset({"succeeded", "partial_failed", "failed"})
DEFAULT_POLL_INTERVAL_SECONDS = 2.0
DEFAULT_POLL_TIMEOUT_SECONDS = 120.0
DEFAULT_MAX_POLL_INTERVAL_SECONDS = 10.0


class JobPollTimeoutError(TimeoutError):
    def __init__(self, job_id: str, timeout_seconds: float, last_job: dict[str, Any] | None = None) -> None:
        status = (last_job or {}).get("status", "unknown")
        super().__init__(
            f"Timed out after {int(round(timeout_seconds))}s waiting for job {job_id} "
            f"(last status: {status}). Call get_job with job_id='{job_id}' to continue checking."
        )
        self.job_id = job_id
        self.timeout_seconds = timeout_seconds
        self.last_job = last_job


def wait_for_job(
    client: PdfPostApiClient,
    job_id: str,
    *,
    poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
    poll_timeout_seconds: float = DEFAULT_POLL_TIMEOUT_SECONDS,
    max_poll_interval_seconds: float = DEFAULT_MAX_POLL_INTERVAL_SECONDS,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock_fn: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    interval = max(0.05, float(poll_interval_seconds))
    timeout = max(0.1, float(poll_timeout_seconds))
    max_interval = max(interval, float(max_poll_interval_seconds))
    deadline = clock_fn() + timeout
    last_job: dict[str, Any] | None = None

    while True:
        try:
            res = client.request_json("GET", f"/jobs/{quote(job_id, safe='')}")
            job = res.data if isinstance(res.data, dict) else {"jobId": job_id, "status": "unknown"}
            last_job = job
            if str(job.get("status") or "") in TERMINAL_JOB_STATUSES:
                return job
            wait_seconds = interval
            interval = min(max_interval, interval * 1.25)
        except PdfPostApiError as err:
            if err.status == 429:
                remaining = deadline - clock_fn()
                if remaining <= 0:
                    raise JobPollTimeoutError(job_id, timeout, last_job) from err
                retry_secs = err.meta.retry_after_secs
                if retry_secs is None and isinstance(err.body, dict):
                    raw_retry = err.body.get("retryAfterSecs")
                    if isinstance(raw_retry, (int, float)):
                        retry_secs = int(raw_retry)
                wait_seconds = max(0.1, min(remaining, float(retry_secs if retry_secs is not None else 2)))
            else:
                raise

        remaining = deadline - clock_fn()
        if remaining <= 0:
            raise JobPollTimeoutError(job_id, timeout, last_job)
        sleep_fn(min(wait_seconds, remaining))
