"""Tests for the sample-floor arithmetic (floor.py)."""

from __future__ import annotations

from fractions import Fraction
import math
import time

import pytest

from measurement_honesty import (
    DEFAULT_MIN_EXPECTED,
    MAX_TRIALS,
    FloorVerdict,
    expected_count,
    floor_verdict,
    zero_is_informative,
)
from measurement_honesty.floor import _binomial_tails, _p_zero


def exact_tails(n: int, p: float, k: int) -> tuple[float, float]:
    """Reference binomial tails in exact rational arithmetic (fine for n up to a few thousand)."""
    prob = Fraction(p)
    pmf = [math.comb(n, j) * prob**j * (1 - prob) ** (n - j) for j in range(n + 1)]
    return float(sum(pmf[: k + 1])), float(sum(pmf[k:]))


# -- expected_count --------------------------------------------------------


def test_expected_count_basic():
    assert expected_count(16, 0.01) == pytest.approx(0.16)
    assert expected_count(300, 0.01) == pytest.approx(3.0)
    assert expected_count(100, 0.5) == 50.0


def test_expected_count_edges():
    assert expected_count(0, 0.5) == 0.0
    assert expected_count(1000, 0.0) == 0.0
    assert expected_count(1000, 1.0) == 1000.0
    assert expected_count(10**12, 1e-6) == pytest.approx(1e6)
    assert expected_count(5, 1) == 5.0
    assert expected_count(10**308, 1) == pytest.approx(1e308)


def test_negative_zero_rate_is_normalised():
    assert math.copysign(1.0, expected_count(10, -0.0)) == 1.0


@pytest.mark.parametrize("n", [-1, 1.5, "10", None, True, 3.0])
def test_expected_count_rejects_bad_n(n):
    with pytest.raises(ValueError, match="n"):
        expected_count(n, 0.1)


@pytest.mark.parametrize("rate", [-0.01, 1.01, float("nan"), float("inf"), "0.1", None, True])
def test_expected_count_rejects_bad_rate(rate):
    with pytest.raises(ValueError, match="rate"):
        expected_count(10, rate)


@pytest.mark.parametrize("power", [309, 400, 5000])
def test_an_n_beyond_float_range_is_a_value_error_not_an_overflow_error(power):
    n = 10**power
    with pytest.raises(ValueError, match="too large"):
        expected_count(n, 1)
    with pytest.raises(ValueError, match="too large"):
        expected_count(n, 0.0)


@pytest.mark.parametrize("power", [309, 400])
@pytest.mark.parametrize("rate", [0.0, 5e-324, 0.5, 1.0])
def test_zero_is_informative_refuses_an_n_beyond_float_range(power, rate):
    # n * rate cannot be formed, so the answer would be a guess: refuse, as expected_count does.
    with pytest.raises(ValueError, match="too large"):
        zero_is_informative(10**power, rate)


def test_zero_is_informative_at_the_edge_of_float_range():
    n = 10**308
    assert zero_is_informative(n, 0.5) is True
    assert zero_is_informative(n, 0.0) is False
    assert zero_is_informative(n, 1e-310) is False  # n * rate = 1e-2


@pytest.mark.parametrize("bad", [10**400, -(10**400)])
def test_a_huge_int_rate_or_alpha_is_a_value_error_not_an_overflow_error(bad):
    for call in (
        lambda: expected_count(10, bad),
        lambda: zero_is_informative(10, bad),
        lambda: floor_verdict(10, 1, bad),
        lambda: zero_is_informative(10, 0.1, alpha=bad),
    ):
        with pytest.raises(ValueError):
            call()


def test_a_tiny_rate_with_a_huge_n_uses_log1p_not_log_of_one_minus_rate():
    # (1 - 3e-18) is 1.0 in floating point, so log(1 - rate) would give P(0) = 1; the exact value is exp(-3).
    assert _p_zero(10**18, 3e-18) == pytest.approx(math.exp(-3.0), rel=1e-9)
    assert zero_is_informative(10**18, 3e-18) is True


def test_zero_is_informative_is_strict_at_exactly_alpha():
    p = _p_zero(10, 0.3)
    assert zero_is_informative(10, 0.3, alpha=p) is False
    assert zero_is_informative(10, 0.3, alpha=math.nextafter(p, 1.0)) is True


def test_a_product_slightly_below_the_floor_stays_inconclusive():
    # 3 - 3e-9: a relative shortfall of 1e-9, far above the 1e-12 rounding tolerance.
    v = floor_verdict(10**9, 0, 2.999999997e-9)
    assert v.inconclusive is True
    # and 1e-14 below (relative) is rounding noise, so it counts as reaching the floor.
    rate = 3e-9 * (1 - 1e-14)
    assert 10**9 * rate < 3.0
    assert floor_verdict(10**9, 0, rate).inconclusive is False


# -- zero_is_informative -----------------------------------------------------


def test_zero_is_not_informative_with_a_small_expectation():
    assert zero_is_informative(16, 0.01) is False
    assert zero_is_informative(21, 0.01) is False


def test_zero_is_informative_with_a_large_expectation():
    assert zero_is_informative(1000, 0.01) is True
    assert zero_is_informative(300, 0.02) is True


def test_zero_is_informative_threshold_is_the_exact_binomial_one():
    # 0.99 ** n first drops below 0.05 at n = 299 (0.99 ** 298 = 0.05006).
    assert 0.99**298 > 0.05 > 0.99**299
    assert zero_is_informative(298, 0.01) is False
    assert zero_is_informative(299, 0.01) is True


def test_zero_is_informative_edges():
    assert zero_is_informative(0, 0.5) is False
    assert zero_is_informative(10**6, 0.0) is False
    assert zero_is_informative(1, 1.0) is True  # a zero is impossible when every trial succeeds
    assert zero_is_informative(10, 1.0) is True
    assert zero_is_informative(0, 1.0) is False


def test_zero_is_informative_uses_the_exact_probability_for_large_rates():
    # exp(-n * rate) = exp(-0.9) = 0.41 but (1 - rate) ** n = 0.1 ** 1 = 0.1: not below 0.05 either.
    assert zero_is_informative(1, 0.9) is False
    # n = 2: exact 0.01 < 0.05 although the Poisson value exp(-1.8) = 0.165 is not.
    assert zero_is_informative(2, 0.9) is True


def test_zero_is_informative_with_a_huge_expectation_does_not_overflow():
    assert zero_is_informative(10**12, 0.5) is True


def test_zero_is_informative_alpha_changes_the_answer():
    assert zero_is_informative(100, 0.01) is False  # P(0) = 0.366
    assert zero_is_informative(100, 0.01, alpha=0.5) is True
    assert zero_is_informative(300, 0.01, alpha=0.01) is False  # 0.049 > 0.01


@pytest.mark.parametrize("alpha", [0, 1, -0.1, 1.5, float("nan"), "0.05", None, True])
def test_zero_is_informative_rejects_bad_alpha(alpha):
    with pytest.raises(ValueError, match="alpha"):
        zero_is_informative(10, 0.1, alpha=alpha)


def test_zero_is_informative_validates_n_and_rate():
    with pytest.raises(ValueError):
        zero_is_informative(-1, 0.1)
    with pytest.raises(ValueError):
        zero_is_informative(10, 2.0)


def test_p_zero_is_the_binomial_probability():
    assert _p_zero(16, 0.01) == pytest.approx(0.99**16, rel=1e-12)
    assert _p_zero(0, 0.3) == 1.0
    assert _p_zero(5, 0.0) == 1.0
    assert _p_zero(5, 1.0) == 0.0
    with pytest.raises(ValueError, match="too large"):
        _p_zero(10**400, 0.01)


def test_binomial_never_gives_a_zero_more_chance_than_poisson():
    for n in (1, 5, 40, 300):
        for rate in (0.001, 0.05, 0.3, 0.9):
            assert _p_zero(n, rate) <= math.exp(-n * rate) + 1e-15


# -- floor_verdict -------------------------------------------------------------


def test_default_floor_is_justified_by_the_exp_bound():
    assert DEFAULT_MIN_EXPECTED == 3.0
    assert -math.log(0.05) < DEFAULT_MIN_EXPECTED
    assert math.exp(-DEFAULT_MIN_EXPECTED) < 0.05
    # At the floor the exact chance of a zero is below 5 % for any n and rate.
    for n, rate in [(3, 1.0), (6, 0.5), (30, 0.1), (300, 0.01), (3000, 0.001)]:
        assert n * rate >= DEFAULT_MIN_EXPECTED
        assert _p_zero(n, rate) < 0.05


def test_below_the_floor_is_inconclusive():
    v = floor_verdict(16, 0, 0.01)
    assert isinstance(v, FloorVerdict)
    assert v.inconclusive is True
    assert v.expected == pytest.approx(0.16)
    assert v.min_expected == DEFAULT_MIN_EXPECTED
    assert v.comparison is None and v.lower_tail is None and v.upper_tail is None


def test_just_below_and_at_the_floor():
    assert floor_verdict(299, 0, 0.01).inconclusive is True
    assert floor_verdict(300, 0, 0.01).inconclusive is False


def test_floating_point_rounding_does_not_turn_away_a_product_equal_to_the_floor():
    assert 625 * 0.0048 != 3.0  # 2.9999999999999996
    assert floor_verdict(625, 0, 0.0048).inconclusive is False
    assert floor_verdict(624, 0, 0.0048).inconclusive is True


def test_min_expected_override():
    assert floor_verdict(100, 0, 0.01, min_expected=5).inconclusive is True
    assert floor_verdict(100, 0, 0.01, min_expected=1).inconclusive is False
    assert floor_verdict(100, 0, 0.01, min_expected=0).inconclusive is False


def test_min_expected_given_as_an_int_is_reported_as_a_float():
    v = floor_verdict(100, 0, 0.01, min_expected=2)
    assert v.min_expected == 2.0 and isinstance(v.min_expected, float)


def test_zero_observed_above_the_floor_reports_p_zero_as_the_lower_tail():
    v = floor_verdict(500, 0, 0.01)
    assert v.inconclusive is False
    assert v.comparison == "below"
    assert v.lower_tail == pytest.approx(0.99**500, rel=1e-9)
    assert v.upper_tail == 1.0


@pytest.mark.parametrize(
    "n, observed, rate",
    [(100, 7, 0.07), (90, 63, 0.7), (170, 119, 0.7), (625, 3, 0.0048), (500, 5, 0.01), (100, 50, 0.5)],
)
def test_a_count_equal_to_the_expectation_is_equal_despite_float_rounding(n, observed, rate):
    v = floor_verdict(n, observed, rate, min_expected=0)
    assert v.comparison == "equal"


def test_the_equal_tolerance_is_tight():
    # 1e-9 away (relative) is not equal; the tolerance is only for rounding noise.
    assert floor_verdict(10**9, 1, 1.000000001e-9, min_expected=0).comparison == "below"
    assert floor_verdict(10**9, 1, 0.999999999e-9, min_expected=0).comparison == "above"


def test_a_lower_tail_is_never_above_one():
    # The sum of the terms is 1.0000000000000002 before it is clamped.
    lower, upper = _binomial_tails(2, 0.705, 2)
    assert lower == 1.0
    assert 0.0 <= upper <= 1.0
    v = floor_verdict(2, 2, 0.705, min_expected=0)
    assert v.lower_tail == 1.0


def test_comparison_directions():
    assert floor_verdict(500, 2, 0.01).comparison == "below"
    assert floor_verdict(500, 5, 0.01).comparison == "equal"
    assert floor_verdict(500, 12, 0.01).comparison == "above"


@pytest.mark.parametrize(
    "n, p, k",
    [
        (500, 0.01, 2),
        (500, 0.01, 0),
        (500, 0.01, 12),
        (100, 0.3, 20),
        (100, 0.5, 40),
        (100, 0.5, 50),
        (100, 0.5, 100),
        (10, 0.9, 10),
        (10, 0.9, 9),
        (10, 0.9, 0),
        (50, 0.999, 49),
        (1, 0.5, 0),
        (1, 0.5, 1),
        (2000, 0.25, 480),
        (2000, 0.25, 520),
        (400, 0.0015, 3),
        (2000, 0.0625, 100),
        (7, 0.4, 3),
    ],
)
def test_tails_match_exact_rational_arithmetic(n, p, k):
    lower, upper = _binomial_tails(n, p, k)
    ref_lower, ref_upper = exact_tails(n, p, k)
    assert lower == pytest.approx(ref_lower, rel=1e-9, abs=1e-300)
    assert upper == pytest.approx(ref_upper, rel=1e-9, abs=1e-300)


def test_tails_at_a_large_rate_are_not_the_poisson_ones():
    v = floor_verdict(100, 20, 0.3)
    assert v.lower_tail == pytest.approx(0.0165, abs=5e-4)
    assert v.upper_tail == pytest.approx(0.991, abs=5e-4)
    v = floor_verdict(100, 40, 0.5)
    assert v.lower_tail == pytest.approx(0.0284, abs=5e-4)
    assert v.upper_tail == pytest.approx(0.982, abs=5e-4)


def test_certain_outcome_has_both_tails_one():
    v = floor_verdict(50, 50, 1.0)
    assert (v.lower_tail, v.upper_tail) == (1.0, 1.0)
    assert v.comparison == "equal"


def test_impossible_shortfall_at_rate_one():
    v = floor_verdict(50, 40, 1.0)
    assert (v.lower_tail, v.upper_tail) == (0.0, 1.0)
    assert v.comparison == "below"


def test_tails_known_values():
    lower, upper = _binomial_tails(4, 0.5, 2)
    assert lower == pytest.approx(11 / 16, rel=1e-12)
    assert upper == pytest.approx(11 / 16, rel=1e-12)


def test_tails_zero_probability():
    assert _binomial_tails(10, 0.0, 0) == (1.0, 1.0)
    assert _binomial_tails(10, 0.0, 3) == (1.0, 0.0)


def test_floor_verdict_with_zero_expectation_allowed():
    v = floor_verdict(100, 0, 0.0, min_expected=0)
    assert v.inconclusive is False
    assert v.comparison == "equal"
    assert (v.lower_tail, v.upper_tail) == (1.0, 1.0)


def test_rate_zero_is_inconclusive_by_default():
    assert floor_verdict(1000, 0, 0.0).inconclusive is True


def test_n_zero_is_inconclusive_by_default():
    v = floor_verdict(0, 0, 0.5)
    assert v.inconclusive is True and v.expected == 0.0


def test_n_zero_with_a_zero_floor():
    v = floor_verdict(0, 0, 0.5, min_expected=0)
    assert (v.lower_tail, v.upper_tail) == (1.0, 1.0)


def test_large_n_runs_quickly_and_stays_in_range():
    v = floor_verdict(10**9, 1_000_000, 0.001)
    assert v.expected == pytest.approx(1e6)
    assert v.comparison == "equal"
    assert v.lower_tail is not None and v.upper_tail is not None
    assert 0.4 < v.lower_tail < 0.6
    assert 0.4 < v.upper_tail < 0.6


def test_large_n_far_from_expectation_gives_a_tiny_tail():
    v = floor_verdict(10**9, 900_000, 0.001)
    assert v.comparison == "below"
    assert v.lower_tail is not None and v.lower_tail < 1e-12
    assert v.upper_tail is not None and v.upper_tail > 0.999999


def test_very_large_expectation_underflows_to_zero_not_nan():
    v = floor_verdict(10**12, 0, 0.5)
    assert v.lower_tail == 0.0
    assert v.upper_tail == 1.0


def test_a_tiny_expectation_is_not_equal_to_zero():
    # expected = 1e-10: far below any count, but not within a relative 1e-12 of 0 (abs_tol must stay 0).
    assert floor_verdict(10**6, 0, 1e-16, min_expected=0).comparison == "below"


def test_a_tiny_floor_is_not_met_by_a_smaller_expectation():
    # min_expected = 5e-10, expected = 1e-11: inconclusive; an absolute tolerance of 1e-9 would let it through.
    assert floor_verdict(10**6, 0, 1e-17, min_expected=5e-10).inconclusive is True


def test_a_relative_difference_of_5e_13_still_counts_as_equal():
    # The documented tolerance is a relative 1e-12; this pins it from below (a 1e-14 tolerance says "below").
    assert floor_verdict(10**9, 1, 1.0000000000005e-9, min_expected=0).comparison == "equal"


def test_a_floor_shortfall_of_5e_13_still_counts_as_reaching_the_floor():
    rate = 3e-9 * (1 - 5e-13)
    assert 10**9 * rate < 3.0
    assert floor_verdict(10**9, 0, rate).inconclusive is False


def test_the_largest_n_finishes_in_bounded_time(speed_unit):
    # Limits are multiples of speed_unit (see conftest.py), never seconds. At the largest n the call
    # takes about 30 units; a call without the cap at n = 10**15 would take thousands.
    start = time.perf_counter()
    v = floor_verdict(MAX_TRIALS, MAX_TRIALS // 2, 0.5)
    assert time.perf_counter() - start < 1000 * speed_unit
    assert v.comparison == "equal"
    assert v.lower_tail is not None and 0.4 < v.lower_tail < 0.6


def test_n_beyond_the_maximum_is_refused():
    # The refusal happens before any work, so the test ends at once; a missing cap would hang here.
    assert MAX_TRIALS == 10**12
    for n in (MAX_TRIALS + 1, 10**20, 10**300, 10**400):
        with pytest.raises(ValueError, match="at most"):
            floor_verdict(n, n, 1.0)


@pytest.mark.parametrize("observed", [-1, 1.5, "1", None, True])
def test_floor_verdict_rejects_bad_observed(observed):
    with pytest.raises(ValueError, match="observed"):
        floor_verdict(10, observed, 0.1)


def test_floor_verdict_rejects_observed_above_n():
    with pytest.raises(ValueError, match="cannot exceed"):
        floor_verdict(10, 11, 0.1)


@pytest.mark.parametrize("floor", [-1, float("nan"), float("inf"), "3", None, True])
def test_floor_verdict_rejects_bad_min_expected(floor):
    with pytest.raises(ValueError, match="min_expected"):
        floor_verdict(100, 1, 0.1, min_expected=floor)


@pytest.mark.parametrize("power", [309, 400])
def test_min_expected_beyond_float_range_is_a_value_error(power):
    with pytest.raises(ValueError, match="min_expected"):
        floor_verdict(100, 0, 0.1, min_expected=10**power)


def test_floor_verdict_validates_n_and_rate():
    with pytest.raises(ValueError):
        floor_verdict(-1, 0, 0.1)
    with pytest.raises(ValueError):
        floor_verdict(10, 0, 1.1)


def test_floor_verdict_is_frozen_and_reports_inputs():
    v = floor_verdict(500, 2, 0.01)
    assert (v.n, v.observed, v.rate) == (500, 2, 0.01)
    with pytest.raises(AttributeError):
        v.n = 1  # type: ignore[misc]


def test_exact_log_gamma_accuracy_at_larger_n():
    # n = 10**5, p = 1/2, k = n / 2: the pmf is comb(n, k) / 2**n, exact in integer arithmetic.
    n = 100_000
    exact_pmf = math.comb(n, n // 2) / 2**n
    lower, upper = _binomial_tails(n, 0.5, n // 2)
    # P(X <= n/2) = 1/2 + pmf/2 for even n, and P(X >= n/2) the same.
    assert lower == pytest.approx(0.5 + exact_pmf / 2, rel=1e-8)
    assert upper == pytest.approx(0.5 + exact_pmf / 2, rel=1e-8)


# -- the tolerance of 1e-12 is pinned from above as well as from below -------------


def test_a_relative_difference_of_2e_12_is_not_equal():
    # The documented tolerance is a relative 1e-12, so a difference twice that is a real one.
    assert floor_verdict(10**9, 1, 1.000000000002e-9, min_expected=0).comparison == "below"
    assert floor_verdict(10**9, 1, 0.999999999998e-9, min_expected=0).comparison == "above"
    # One count in 5e11, at a rate of 1 where the tails are immediate.
    n = 5 * 10**11
    assert floor_verdict(n, n - 1, 1.0, min_expected=0).comparison == "below"
    assert floor_verdict(n, n, 1.0, min_expected=0).comparison == "equal"


def test_a_floor_shortfall_of_2e_12_is_inconclusive():
    rate = 3e-9 * (1 - 2e-12)
    assert 10**9 * rate < 3.0
    assert floor_verdict(10**9, 0, rate).inconclusive is True
    n = 5 * 10**11
    assert floor_verdict(n, 0, 1.0, min_expected=n + 1).inconclusive is True
    assert floor_verdict(n, 0, 1.0, min_expected=n).inconclusive is False


# -- far tails, the upper branch at large n, and the loops that stop at once -------------


def exact_tail(n: int, p: float, k: int, side: str) -> float:
    """One tail in exact rational arithmetic, summing only the terms that belong to it."""
    prob = Fraction(p)
    indices = range(0, k + 1) if side == "lower" else range(k, n + 1)
    return float(sum(math.comb(n, j) * prob**j * (1 - prob) ** (n - j) for j in indices))


@pytest.mark.parametrize("n, p, k", [(600, 0.01, 60), (400, 0.002, 30), (400, 0.5, 280), (300, 0.3, 200)])
def test_far_upper_tails_match_exact_rational_arithmetic(n, p, k):
    ref = exact_tail(n, p, k, "upper")
    assert 0.0 < ref < 1e-9  # a far tail: the cut-off must not truncate it
    assert _binomial_tails(n, p, k)[1] == pytest.approx(ref, rel=1e-9)


@pytest.mark.parametrize("n, p, k", [(600, 0.5, 220), (500, 0.2, 40), (1500, 0.01, 0), (300, 0.7, 150)])
def test_far_lower_tails_match_exact_rational_arithmetic(n, p, k):
    ref = exact_tail(n, p, k, "lower")
    assert 0.0 < ref < 1e-6
    assert _binomial_tails(n, p, k)[0] == pytest.approx(ref, rel=1e-9)


def test_far_upper_tails_at_large_n_against_a_high_precision_series():
    # References: 40-digit series seeded with log-gamma, agreeing with scipy to 1e-11.
    assert _binomial_tails(10**6, 1e-3, 1500)[1] == pytest.approx(2.78061542541e-49, rel=1e-6)
    assert _binomial_tails(10**5, 1e-3, 300)[1] == pytest.approx(1.48930438815e-58, rel=1e-6)
    assert _binomial_tails(3 * 10**7, 1e-3, 31_400)[1] == pytest.approx(5.14234103758e-16, rel=1e-5)


def test_the_upper_branch_at_large_n_is_bounded_by_the_spread_not_by_n(speed_unit):
    start = time.perf_counter()
    lower, upper = _binomial_tails(3 * 10**7, 1e-3, 30_000 + 800)  # k above the mean, n large
    assert time.perf_counter() - start < 100 * speed_unit
    assert 0.0 < upper < 1e-4 and lower > 0.999


def test_a_start_term_that_underflows_ends_the_loop_at_once_on_both_sides(speed_unit):
    n = 10**8
    start = time.perf_counter()
    assert _binomial_tails(n, 0.5, 4 * 10**7) == (0.0, 1.0)  # far below the mean: the term is exactly 0.0
    assert _binomial_tails(n, 0.5, 6 * 10**7) == (1.0, 0.0)  # far above it
    assert time.perf_counter() - start < 100 * speed_unit


@pytest.mark.parametrize("n, p, k", [(5, 0.8452531561278012, 5), (7, 0.9, 7), (2, 0.705, 2), (40, 0.5, 20)])
def test_tails_stay_in_the_unit_interval(n, p, k):
    lower, upper = _binomial_tails(n, p, k)
    assert 0.0 <= lower <= 1.0 and 0.0 <= upper <= 1.0
    assert lower + upper >= 1.0 - 1e-12
