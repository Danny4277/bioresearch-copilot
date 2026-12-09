"""Shared test fixtures."""

import pytest


@pytest.fixture(autouse=True)
def fresh_hosting_state():
    """Each test starts as a freshly started process would: empty counters, no shared
    pause, empty report cache. (app.resources.hosting is process-wide by design.)"""
    from app import resources

    resources.hosting.clear()
    yield
    resources.hosting.clear()
