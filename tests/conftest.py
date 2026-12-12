"""Shared test fixtures."""

import pytest


@pytest.fixture(autouse=True)
def no_retrieval_override(monkeypatch):
    """A researcher's own BIOCOPILOT_RETRIEVAL must not change what the tests exercise."""
    monkeypatch.delenv("BIOCOPILOT_RETRIEVAL", raising=False)


@pytest.fixture(autouse=True)
def fresh_hosting_state():
    """Each test starts as a freshly started process would: empty counters, no shared
    pause, empty report cache. (app.resources.hosting is process-wide by design.)"""
    from app import resources

    resources.hosting.clear()
    yield
    resources.hosting.clear()
