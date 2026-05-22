from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from app.services.processing_lock_service import ProcessingLockService


def test_acquire_and_release():
    svc = ProcessingLockService()
    svc.acquire(user_id="user1", job_type="transcribe")
    status = svc.status(user_id="user1")
    assert status["locked"] is True
    assert status["job_type"] == "transcribe"

    svc.release(user_id="user1")
    status = svc.status(user_id="user1")
    assert status["locked"] is False
    assert status["job_type"] is None


def test_double_acquire_raises_conflict():
    svc = ProcessingLockService()
    svc.acquire(user_id="user1", job_type="transcribe")
    with pytest.raises(HTTPException) as exc_info:
        svc.acquire(user_id="user1", job_type="summarize")
    assert exc_info.value.status_code == 409
    svc.release(user_id="user1")


def test_different_users_can_lock_independently():
    svc = ProcessingLockService()
    svc.acquire(user_id="alice", job_type="transcribe")
    svc.acquire(user_id="bob", job_type="summarize")
    assert svc.status(user_id="alice")["locked"] is True
    assert svc.status(user_id="bob")["locked"] is True
    svc.release(user_id="alice")
    svc.release(user_id="bob")


def test_release_nonexistent_is_noop():
    svc = ProcessingLockService()
    svc.release(user_id="ghost")  # Should not raise


def test_stale_lock_cleared_on_next_call():
    svc = ProcessingLockService(stale_after_seconds=60)
    svc.acquire(user_id="user1", job_type="transcribe")
    # Manually backdate the lock acquisition time
    svc._locks["user1"].acquired_at -= 3700  # older than 60 min
    # Next call that triggers clear_stale should remove it
    status = svc.status(user_id="user1")
    assert status["locked"] is False


@pytest.mark.asyncio
async def test_run_with_lock_releases_on_success():
    svc = ProcessingLockService()
    result = await svc.run_with_lock(
        user_id="user1",
        job_type="summarize",
        operation=asyncio.coroutine(lambda: {"answer": 42}) if False else (lambda: asyncio.sleep(0, result=None)),
    )
    assert svc.status(user_id="user1")["locked"] is False


@pytest.mark.asyncio
async def test_run_with_lock_releases_on_error():
    svc = ProcessingLockService()

    async def failing():
        raise ValueError("boom")

    with pytest.raises(ValueError):
        await svc.run_with_lock(user_id="user1", job_type="transcribe", operation=failing)
    assert svc.status(user_id="user1")["locked"] is False


@pytest.mark.asyncio
async def test_run_with_lock_returns_result():
    svc = ProcessingLockService()

    async def work():
        return {"data": "ok"}

    result = await svc.run_with_lock(user_id="user1", job_type="transcribe", operation=work)
    assert result == {"data": "ok"}
