"""Shared test fixtures."""

from __future__ import annotations

import time

import pytest


@pytest.fixture(scope="session")
def speed_unit() -> float:
    """Seconds one fixed piece of pure-Python work takes on this machine, now.

    The timing tests state their limits as multiples of this unit instead of in seconds, so a slow or
    busy machine moves the limit with it: no test depends on wall-clock speed in absolute terms.
    """
    best = float("inf")
    for _ in range(7):
        start = time.perf_counter()
        sum(range(1_000_000))
        best = min(best, time.perf_counter() - start)
    return best
