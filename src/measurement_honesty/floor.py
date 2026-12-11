"""Arithmetic for reading a zero (or a small count) below a sample floor.

Model: ``n`` independent trials, each succeeding with probability ``rate``
(a benchmark conversion rate, say). The number of successes is then binomial
with mean ``n * rate``; this module calls that the *expected count*, and all
probabilities below are exact binomial probabilities. The chance of seeing no
success at all is::

    P(0) = (1 - rate) ** n

Why the default floor is 3 expected successes: ``(1 - rate) ** n`` is never
larger than ``exp(-n * rate)``, so once ``n * rate >= 3`` the chance of a zero
is at most ``exp(-3) = 0.0498``, below 5 %, whatever the rate and ``n``.
(``exp(-e) < 0.05`` first holds at ``e = -ln(0.05) = 2.9957``.)

This is a screening heuristic for the question "could I have expected to see
anything yet?". It is **not** a significance test and **not** a power analysis,
and it does not compare two variants. Use a statistics package for an A/B
comparison.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal

#: Default for :func:`floor_verdict`. With an expected count ``e`` the chance of
#: a zero is at most ``exp(-e)``, and ``exp(-e) < 0.05`` first holds at
#: ``e = 2.9957``; 3.0 is that threshold rounded up. Below it a zero is not
#: unusual (it happens more than 1 time in 20), so an observed count tells you
#: little about whether the rate is lower than assumed.
DEFAULT_MIN_EXPECTED = 3.0

#: Largest ``n`` that :func:`floor_verdict` accepts. The tail sums take a number
#: of steps proportional to the standard deviation of the count, at most
#: ``sqrt(n) / 2``, so this bound keeps one call to about a second.
MAX_TRIALS = 10**12

# Stop summing probability terms once they are this small relative to the sum.
_TERM_CUTOFF = 1e-18


# == Input checks ==


def _check_count(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}")
    if value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}")
    return value


def _check_rate(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"rate must be a number between 0 and 1, got {value!r}")
    try:
        rate = float(value)
    except OverflowError:
        raise ValueError("rate must be between 0 and 1 inclusive, got a number too large for a float") from None
    if not (0.0 <= rate <= 1.0):
        raise ValueError(f"rate must be between 0 and 1 inclusive, got {value!r}")
    return rate + 0.0  # turns -0.0 into 0.0


def _check_open_unit(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number strictly between 0 and 1, got {value!r}")
    try:
        number = float(value)
    except OverflowError:
        raise ValueError(f"{name} must be strictly between 0 and 1, got a number too large for a float") from None
    if not (0.0 < number < 1.0):
        raise ValueError(f"{name} must be strictly between 0 and 1, got {value!r}")
    return number


# == Expected count and the value of a zero ==


def expected_count(n: int, rate: float) -> float:
    """Return ``n * rate``, the number of successes expected in ``n`` trials.

    Raises:
        ValueError: ``n`` is not a non-negative integer (or is too large to be
            a float, about 1.8e308), or ``rate`` is not in ``[0, 1]``.
    """
    count = _check_count(n, "n")
    prob = _check_rate(rate)
    try:
        return count * prob
    except OverflowError:
        raise ValueError("n is too large to multiply by a rate (the limit is about 1.8e308)") from None


def _p_zero(n: int, rate: float) -> float:
    """Return the exact probability of no success in ``n`` trials, ``(1 - rate) ** n``.

    Raises:
        ValueError: ``n`` or ``rate`` is invalid.
    """
    count = _check_count(n, "n")
    prob = _check_rate(rate)
    try:
        trials = float(count)
    except OverflowError:
        raise ValueError("n is too large to use as a float (the limit is about 1.8e308)") from None
    if count == 0 or prob == 0.0:
        return 1.0
    if prob == 1.0:
        return 0.0
    return math.exp(trials * math.log1p(-prob))


def zero_is_informative(n: int, rate: float, *, alpha: float = 0.05) -> bool:
    """Return whether observing zero successes would be evidence against ``rate``.

    A zero is evidence only when it is unlikely under the assumed rate, that is
    when ``P(0) = (1 - rate) ** n`` is below ``alpha``. When it is not, a zero is
    the ordinary outcome and convicts nothing. With ``rate = 1`` and ``n >= 1``
    a zero is impossible, so it is informative. The comparison is strict and is
    made in floating point, so when ``P(0)`` equals ``alpha`` to within one unit
    in the last place the answer can go either way.

    Raises:
        ValueError: ``n`` or ``rate`` is invalid, ``n`` is too large to be a
            float (about 1.8e308), or ``alpha`` is not strictly between 0 and 1.
    """
    a = _check_open_unit(alpha, "alpha")
    return _p_zero(n, rate) < a


# == Binomial tails ==


def _log_pmf(n: int, p: float, k: int) -> float:
    return (
        math.lgamma(n + 1)
        - math.lgamma(k + 1)
        - math.lgamma(n - k + 1)
        + k * math.log(p)
        + (n - k) * math.log1p(-p)
    )


def _binomial_tails(n: int, p: float, k: int) -> tuple[float, float]:
    """Return ``(P(X <= k), P(X >= k))`` for ``X ~ Binomial(n, p)``, ``0 <= k <= n``.

    Terms are built outwards from ``k`` by the ratio of neighbouring
    probabilities, so the work is proportional to the spread of the
    distribution and nothing underflows for a large ``n``. The tail that lies
    away from the bulk is summed directly; the other is its complement, which
    is accurate because it is not small.
    """
    if p == 0.0:
        return 1.0, 1.0 if k == 0 else 0.0
    if p == 1.0:
        return (1.0 if k == n else 0.0), 1.0
    q = 1.0 - p
    pmf_k = math.exp(_log_pmf(n, p, k))
    total, term, j = pmf_k, pmf_k, k
    if k <= (n + 1) * p:
        # Lower tail: terms shrink as j falls from k, since k <= (n + 1) p.
        while j > 0 and term > _TERM_CUTOFF * total:
            term *= j * q / ((n - j + 1) * p)
            j -= 1
            total += term
        lower = min(1.0, total)
        upper = max(0.0, min(1.0, 1.0 - (lower - pmf_k)))
        return lower, upper
    # Upper tail: terms shrink as j rises from k, since k > (n + 1) p.
    while j < n and term > _TERM_CUTOFF * total:
        term *= (n - j) * p / ((j + 1) * q)
        j += 1
        total += term
    upper = min(1.0, total)
    lower = max(0.0, min(1.0, 1.0 - (upper - pmf_k)))
    return lower, upper


# == Verdict ==


@dataclass(frozen=True)
class FloorVerdict:
    """Result of :func:`floor_verdict`.

    Attributes:
        n: number of trials.
        observed: number of successes seen.
        rate: the benchmark rate the expectation comes from.
        expected: ``n * rate``.
        min_expected: the floor the expectation was held to.
        inconclusive: ``True`` when ``expected < min_expected``. Nothing about
            the rate can be concluded from the count, and the fields below are
            ``None``.
        comparison: ``"below"``, ``"equal"`` or ``"above"``: ``observed``
            against ``expected``. ``None`` when inconclusive.
        lower_tail: ``P(X <= observed)`` for ``X`` binomial with ``n`` trials and
            probability ``rate``. ``None`` when inconclusive.
        upper_tail: ``P(X >= observed)`` for the same ``X``. ``None`` when
            inconclusive.
    """

    n: int
    observed: int
    rate: float
    expected: float
    min_expected: float
    inconclusive: bool
    comparison: Literal["below", "equal", "above"] | None = None
    lower_tail: float | None = None
    upper_tail: float | None = None


def floor_verdict(n: int, observed: int, rate: float, *, min_expected: float = DEFAULT_MIN_EXPECTED) -> FloorVerdict:
    """Hold an observed count to the expectation set by ``n`` and ``rate``.

    If ``n * rate`` is below ``min_expected`` the verdict is ``inconclusive``:
    with so little expected, the count could not have told you much either way.
    (A product within a relative 1e-12 of ``min_expected`` counts as reaching it,
    so that ``625 * 0.0048`` is not turned away by floating-point rounding; the
    same tolerance decides when ``observed`` counts as ``"equal"`` to the
    expectation.) Otherwise
    the verdict compares ``observed`` with the expectation and gives both exact
    binomial tail probabilities, ``P(X <= observed)`` and ``P(X >= observed)``.
    A small tail on the side where the count fell is the unusual direction;
    neither tail is a p-value for a hypothesis you chose after seeing the data.

    ``n`` may be at most :data:`MAX_TRIALS` (10**12); the cost of the tail sums
    grows with the standard deviation of the count, not with ``n``. A tail
    probability smaller than about 1e-308 has lost precision and one smaller
    than about 5e-324 is reported as ``0.0`` (floating-point underflow). The
    relative error of a tail comes from the log-gamma evaluation and grows with
    ``n``; the README gives the figures measured.

    Raises:
        ValueError: ``n`` or ``observed`` is not a non-negative integer,
            ``n`` exceeds :data:`MAX_TRIALS`, ``observed > n``, ``rate`` is
            not in ``[0, 1]``, or ``min_expected`` is negative, too large for a
            float, or not a finite number.
    """
    n = _check_count(n, "n")
    if n > MAX_TRIALS:
        raise ValueError(f"n must be at most {MAX_TRIALS} (10**12)")
    observed = _check_count(observed, "observed")
    if observed > n:
        raise ValueError(f"observed ({observed}) cannot exceed n ({n})")
    if isinstance(min_expected, bool) or not isinstance(min_expected, (int, float)):
        raise ValueError(f"min_expected must be a number, got {min_expected!r}")
    try:
        floor = float(min_expected)
    except OverflowError:
        raise ValueError("min_expected is too large to be a float") from None
    if not math.isfinite(floor) or floor < 0:
        raise ValueError(f"min_expected must be a finite number >= 0, got {min_expected!r}")
    prob = _check_rate(rate)
    expected = expected_count(n, prob)
    if expected < floor and not math.isclose(expected, floor, rel_tol=1e-12, abs_tol=0.0):
        return FloorVerdict(
            n=n, observed=observed, rate=prob, expected=expected, min_expected=floor, inconclusive=True
        )
    lower, upper = _binomial_tails(n, prob, observed)
    comparison: Literal["below", "equal", "above"]
    if math.isclose(observed, expected, rel_tol=1e-12, abs_tol=0.0):
        comparison = "equal"
    elif observed < expected:
        comparison = "below"
    else:
        comparison = "above"
    return FloorVerdict(
        n=n,
        observed=observed,
        rate=prob,
        expected=expected,
        min_expected=floor,
        inconclusive=False,
        comparison=comparison,
        lower_tail=lower,
        upper_tail=upper,
    )
