import httpx
import pytest

from client import JobPollTimeoutError, PdfPostApiClient, wait_for_job

VALID_KEY = "ppk_" + ("B" * 43)


def test_wait_for_job_backoff_until_terminal() -> None:
    statuses = ["queued", "processing", "assembling", "partial_failed"]
    idx = 0
    sleeps: list[float] = []
    clock = [0.0]

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal idx
        status = statuses[idx]
        idx += 1
        return httpx.Response(200, json={"jobId": "J1", "status": status})

    def sleep_fn(secs: float) -> None:
        sleeps.append(round(secs, 4))
        clock[0] += secs

    client = PdfPostApiClient(api_key=VALID_KEY, transport=httpx.MockTransport(handler))
    job = wait_for_job(client, "J1", poll_interval_seconds=1.0, poll_timeout_seconds=60.0, sleep_fn=sleep_fn, clock_fn=lambda: clock[0])
    assert job["status"] == "partial_failed"
    assert sleeps == [1.0, 1.25, 1.5625]


def test_wait_for_job_honors_429_retry_after() -> None:
    calls = 0
    sleeps: list[float] = []
    clock = [0.0]

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                429,
                json={"error": "rate_limit_exceeded", "message": "slow down", "retryAfterSecs": 3},
                headers={"Retry-After": "3"},
            )
        return httpx.Response(200, json={"jobId": "J2", "status": "succeeded"})

    def sleep_fn(secs: float) -> None:
        sleeps.append(secs)
        clock[0] += secs

    client = PdfPostApiClient(api_key=VALID_KEY, transport=httpx.MockTransport(handler))
    job = wait_for_job(client, "J2", poll_interval_seconds=1.0, poll_timeout_seconds=30.0, sleep_fn=sleep_fn, clock_fn=lambda: clock[0])
    assert job["status"] == "succeeded"
    assert sleeps == [3.0]


def test_wait_for_job_timeout_preserves_job_id_and_last_job() -> None:
    clock = [0.0]

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"jobId": "J3", "status": "processing", "progressPct": 40})

    def sleep_fn(secs: float) -> None:
        clock[0] += secs

    client = PdfPostApiClient(api_key=VALID_KEY, transport=httpx.MockTransport(handler))
    with pytest.raises(JobPollTimeoutError) as exc_info:
        wait_for_job(client, "J3", poll_interval_seconds=1.0, poll_timeout_seconds=2.5, sleep_fn=sleep_fn, clock_fn=lambda: clock[0])
    assert exc_info.value.job_id == "J3"
    assert exc_info.value.last_job == {"jobId": "J3", "status": "processing", "progressPct": 40}
