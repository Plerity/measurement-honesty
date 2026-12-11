"""Tests for the citation line parser (citation.py)."""

from __future__ import annotations

import datetime
import itertools
import random
import re
import time

import pytest

from measurement_honesty import DEFAULT_POLICY, MAX_CITATION_LENGTH, Citation, Policy, parse_citation
import measurement_honesty.citation as _citation_module


def test_parses_the_documented_format_with_an_em_dash():
    c = parse_citation("reply rate about 3% — vendor benchmark report (2026-03-01), vendor-sourced")
    assert c == Citation(
        claim="reply rate about 3%",
        source="vendor benchmark report",
        date=datetime.date(2026, 3, 1),
        tier="vendor-sourced",
    )


def test_parses_double_hyphen_separator():
    c = parse_citation("21 report views -- analytics export (2026-09-02), internal-measured")
    assert c is not None
    assert c.claim == "21 report views"
    assert c.source == "analytics export"
    assert c.tier == "internal-measured"


@pytest.mark.parametrize("tier", ["internal-measured", "vendor-sourced", "live-URL", "pending-measurement"])
def test_every_default_tier_is_accepted(tier):
    assert parse_citation(f"x — y (2026-01-01), {tier}") is not None


def test_surrounding_whitespace_is_ignored():
    assert parse_citation("  x — y (2026-01-01),   live-URL  \n") is not None


def test_claim_may_contain_parentheses_and_hyphens():
    c = parse_citation("partial gate +78% (3.7% vs 2.08%) — widget vendor studies (2026-09-02), vendor-sourced")
    assert c is not None
    assert c.claim == "partial gate +78% (3.7% vs 2.08%)"
    assert c.source == "widget vendor studies"


def test_source_may_contain_parentheses_and_a_dash():
    c = parse_citation("fee $149 per month — pricing page (public) — checked live (2026-09-02), live-URL")
    assert c is not None
    assert c.claim == "fee $149 per month"
    assert c.source == "pricing page (public) — checked live"


def test_claim_ends_at_the_first_separator():
    c = parse_citation("a -- b -- c (2026-01-01), live-URL")
    assert c is not None
    assert (c.claim, c.source) == ("a", "b -- c")


@pytest.mark.parametrize(
    "line",
    [
        "x — y (2026-02-30), vendor-sourced",  # no such day
        "x — y (2026-13-01), vendor-sourced",  # no such month
        "x — y (2026-00-10), vendor-sourced",
        "x — y (2026-1-1), vendor-sourced",  # not zero-padded
        "x — y (26-01-01), vendor-sourced",
        "x — y (01/02/2026), vendor-sourced",
        "x — y (2026-01-01 10:00), vendor-sourced",
        "x — y (٢٠٢٦-٠١-٠١), vendor-sourced",  # non-ASCII digits
        "x — y (2026-01-01 ), vendor-sourced",
    ],
)
def test_bad_dates_are_rejected(line):
    assert parse_citation(line) is None


def test_leap_day_is_checked():
    assert parse_citation("x — y (2024-02-29), live-URL") is not None
    assert parse_citation("x — y (2026-02-29), live-URL") is None


@pytest.mark.parametrize("tier", ["unknown", "Vendor-Sourced", "", "vendor sourced", "internal-measured extra"])
def test_unknown_tiers_are_rejected(tier):
    assert parse_citation(f"x — y (2026-01-01), {tier}") is None


def test_tier_comes_from_the_policy():
    policy = Policy(
        statuses=frozenset({"s"}),
        measured_statuses=frozenset(),
        awaiting_statuses=frozenset(),
        tiers=frozenset({"gold", "silver"}),
        measured_tiers=frozenset({"gold"}),
    )
    assert parse_citation("x — y (2026-01-01), gold", policy=policy) is not None
    assert parse_citation("x — y (2026-01-01), live-URL", policy=policy) is None
    assert parse_citation("x — y (2026-01-01), gold") is None


@pytest.mark.parametrize(
    "line",
    [
        "",
        "   ",
        "no separator (2026-01-01), live-URL",
        "x — y, live-URL",  # no date
        "x — y (2026-01-01)",  # no tier
        "x — y (2026-01-01) live-URL",  # no comma
        "— y (2026-01-01), live-URL",  # no claim
        "x — (2026-01-01), live-URL",  # no source
        "x - y (2026-01-01), live-URL",  # single hyphen is not a separator
        "x – y (2026-01-01), live-URL",  # en dash is not a separator
        "x—y (2026-01-01), live-URL",  # no spaces around the dash
        "x — y (2026-01-01), live-URL\nsecond line",
        "x — y (2026-01-01), live-URL, extra",
    ],
)
def test_malformed_lines_are_rejected(line):
    assert parse_citation(line) is None


@pytest.mark.parametrize("value", [None, 5, b"x -- y (2026-01-01), live-URL", ["x"]])
def test_non_text_input_returns_none(value):
    assert parse_citation(value) is None  # type: ignore[arg-type]


def test_no_space_after_the_comma_is_accepted():
    c = parse_citation("x — y (2026-01-01),live-URL")
    assert c is not None and c.tier == "live-URL"


@pytest.mark.parametrize(
    "line",
    [
        "x — y (2026-01-01), live-URL, vendor-sourced",
        "x — y (2026-01-01), live,URL",
        "x — y (2026-01-01), live URL",
    ],
)
def test_a_tier_cannot_contain_a_comma_or_white_space(line):
    assert parse_citation(line) is None


def test_a_custom_tier_with_a_space_can_never_match():
    policy = Policy(
        statuses=frozenset({"s"}),
        measured_statuses=frozenset(),
        awaiting_statuses=frozenset(),
        tiers=frozenset({"internal measured"}),
        measured_tiers=frozenset(),
    )
    assert parse_citation("x — y (2026-01-01), internal measured", policy=policy) is None


def test_whitespace_only_source_is_rejected():
    assert parse_citation("x —   (2026-01-01), live-URL") is None


@pytest.mark.parametrize(
    "line",
    [
        "x — y\n(2026-01-01), live-URL",  # line break between source and date
        "x — y\t(2026-01-01), live-URL",
        "x\t—\ty (2026-01-01), live-URL",
        "x" + chr(0xA0) + "—" + chr(0xA0) + "y (2026-01-01), live-URL",
        "x — y" + chr(0xA0) + "(2026-01-01), live-URL",
    ],
)
def test_only_plain_spaces_separate_the_parts(line):
    assert parse_citation(line) is None


def test_several_plain_spaces_are_fine():
    c = parse_citation("x   —   y   (2026-01-01), live-URL")
    assert c is not None and (c.claim, c.source) == ("x", "y")


def test_line_length_limit_is_documented_and_enforced():
    assert MAX_CITATION_LENGTH == 4096
    base = "x — y (2026-01-01), live-URL"
    padded_ok = "x" * (MAX_CITATION_LENGTH - len(base) + 1) + base[1:]
    assert len(padded_ok) == MAX_CITATION_LENGTH
    assert parse_citation(padded_ok) is not None
    assert parse_citation("x" + padded_ok) is None


# No test here states a limit in seconds. A timing test compares the parse with `speed_unit` (the time
# of a fixed piece of pure-Python work, measured in the same run), so a slow or busy machine moves the
# limit with it. A line that the old, backtracking pattern needed 7 to 30 seconds for is 300 to 1,500
# units on a machine where the unit is 20 ms; the current pattern needs at most about 5.
SLOW_LIMIT_UNITS = 100


def _assert_parse_is_fast(line, speed_unit, repeats=3):
    """Fail if even the best of a few parses takes more than SLOW_LIMIT_UNITS units."""
    limit = SLOW_LIMIT_UNITS * speed_unit
    best = float("inf")
    for _ in range(repeats):
        start = time.perf_counter()
        parse_citation(line)
        best = min(best, time.perf_counter() - start)
        if best < limit:
            return
    pytest.fail(f"parsing a {len(line)}-character line took {best / speed_unit:.0f} speed units (limit {SLOW_LIMIT_UNITS})")


@pytest.mark.parametrize(
    "line",
    [
        "a -- a" * 20_000,
        " — x" * 25_000,
        "x" + " " * 100_000 + "y",
        "x — " + "(" * 100_000,
        "x — y " + "(2026-01-01), " * 10_000,
    ],
)
def test_long_adversarial_lines_are_rejected_in_bounded_time(line, speed_unit):
    _assert_parse_is_fast(line, speed_unit)
    assert parse_citation(line) is None


@pytest.mark.parametrize(
    "line",
    [
        "a -- a" * 680,
        " — x" * 1000,
        "x" + " " * 4000 + "y",
        "x — " + "(" * 4000,
        "x — y " + "(2026-01-01), " * 290,
    ],
)
def test_adversarial_lines_at_the_length_limit_are_fast(line, speed_unit):
    assert len(line) <= MAX_CITATION_LENGTH
    _assert_parse_is_fast(line, speed_unit)


@pytest.mark.parametrize(
    "line",
    [
        "x -- " + " " * 4000 + "z",
        "x" + " -- " * 10 + " " * 4000 + "z",
        "x" + " -- " * 150 + " " * 3400 + "z",
        "x" + "   --   " * 50 + " " * 3000 + "z",
        "x" + "   --   " * 100 + " " * 3000 + "z",
        "x" + "   --   " * 20 + " " * 3500 + "z",
        "x" + " " * 4000 + "z",
        "a -- " * 800,
        "a -- " * 400 + " " * 2000 + "(2026-01-01),",
        ("a -- " * 300) + "y (2026-01-01)," + " " * 2000 + "a b",
        "x" + " — " * 10 + " " * 4000 + "z",
        "x —" + " " * 4000 + "(2026-01-01), live-URL" + " " * 10,
    ],
    ids=lambda s: f"len{len(s)}-{s[:12]!r}",
)
def test_separator_and_space_run_shapes_are_fast_up_to_the_cap(line, speed_unit):
    _assert_parse_is_fast(line[:MAX_CITATION_LENGTH], speed_unit)


D = "—"

# Each lookaround in the pattern, and the same text with it removed. The lookarounds keep a run of
# spaces from being split in many ways between the claim, the separator and the source. Removing one
# makes parsing the matching line below 40 to 900 times slower here, so the real pattern must be
# several times faster than the variant on the same machine in the same run: a comparison that does
# not depend on how fast the machine is, and that fails if a lookaround is ever dropped.
_LOOKAROUNDS = {
    "claim lookbehind": ("(?<![ ])[ ]+(?:" + D + "|--)", "[ ]+(?:" + D + "|--)", "x" + " " * 4000 + "y"),
    "source lookahead": ("[ ]+(?![ ])(?P<source>", "[ ]+(?P<source>", "x -- " + " " * 4000 + "z"),
    "source lookbehind": (
        "(?P<source>.+?)(?<![ ])[ ]+",
        "(?P<source>.+?)[ ]+",
        "x" + " -- " * 150 + " " * 3400 + "z",
    ),
}


def _best_time(pattern, line, repeats=5):
    best = float("inf")
    for _ in range(repeats):
        start = time.perf_counter()
        pattern.fullmatch(line)
        best = min(best, time.perf_counter() - start)
    return best


@pytest.mark.parametrize("name", sorted(_LOOKAROUNDS))
def test_every_lookaround_in_the_pattern_is_needed_for_speed(name):
    text, without, line = _LOOKAROUNDS[name]
    real = _citation_module._PATTERN
    assert text in real.pattern, f"the {name} is missing from the citation pattern"
    variant = re.compile(real.pattern.replace(text, without, 1))
    assert variant.pattern != real.pattern
    line = line[:MAX_CITATION_LENGTH].strip()
    assert _best_time(variant, line) > 4 * _best_time(real, line)


def test_the_worst_shape_found_by_search_is_bounded(speed_unit):
    line = ("x" + (" " + D) * 1228 + " (2026-01-01)," * 117)[:MAX_CITATION_LENGTH]
    _assert_parse_is_fast(line, speed_unit)


def test_a_claim_ending_in_a_tab_is_stripped():
    c = parse_citation("x\t -- y (2026-01-01), live-URL")
    assert c is not None and (c.claim, c.source) == ("x", "y")


@pytest.mark.parametrize("blank", ["\t", chr(0xA0), "\t" + chr(0xA0), chr(0x3000)])
def test_a_source_of_only_non_space_white_space_is_rejected(blank):
    assert parse_citation(f"x -- {blank} (2026-01-01), live-URL") is None


def test_a_long_run_of_spaces_around_a_real_citation_still_parses():
    line = "x" + " " * 1500 + "—" + " " * 1500 + "y" + " " * 500 + "(2026-01-01), live-URL"
    assert len(line) <= MAX_CITATION_LENGTH
    c = parse_citation(line)
    assert c is not None and (c.claim, c.source) == ("x", "y")


def test_a_tab_on_one_side_of_the_separator_is_not_a_space():
    assert parse_citation("x\t— y (2026-01-01), live-URL") is None
    assert parse_citation("x\t-- y (2026-01-01), live-URL") is None
    assert parse_citation("x —\ty (2026-01-01), live-URL") is None
    assert parse_citation("x — y\t(2026-01-01), live-URL") is None


# The pattern this package shipped before the rewrite that made each run of spaces belong to one place.
# The rewrite must accept and split exactly the same lines.
_OLD_PATTERN = re.compile(
    r"(?P<claim>.+?)[ ]+(?:—|--)[ ]+(?P<source>.+)[ ]+\((?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2})\),[ ]*(?P<tier>[^\s,]+)"
)


def _old_parse(line):
    match = _OLD_PATTERN.fullmatch(line.strip())
    if match is None:
        return None
    try:
        date = datetime.date.fromisoformat(match["date"])
    except ValueError:
        return None
    if match["tier"] not in DEFAULT_POLICY.tiers:
        return None
    claim, source = match["claim"].strip(), match["source"].strip()
    if not claim or not source:
        return None
    return Citation(claim=claim, source=source, date=date, tier=match["tier"])


_ATOMS = [
    " ", "  ", "x", "y", "-", "--", "—", "–", "(", ")", ",", "(2026-01-01)", "(2026-02-30)", "), ",
    "live-URL", "vendor-sourced", "\t", "\n", "z z", "2026-01-01",
]  # fmt: skip


def test_the_rewritten_pattern_agrees_with_the_old_one_on_random_lines():
    rng = random.Random(7)
    for _ in range(40_000):
        line = "".join(rng.choice(_ATOMS) for _ in range(rng.randint(1, 14)))
        assert parse_citation(line) == _old_parse(line), repr(line)


def test_the_rewritten_pattern_agrees_with_the_old_one_on_structured_lines():
    claims = ["x", "a b", "x (1)", "x -- y", "7%"]
    separators = ["--", "—", "-", "–"]
    sources = ["y", "p (q)", "a — b", "u (2026-01-01), t"]
    dates = ["(2026-01-01)", "(2026-13-01)", "(26-01-01)"]
    tiers = ["live-URL", "vendor-sourced", "nope", "live-URL, x"]
    spaces = [" ", "  ", "   "]
    checked = 0
    for claim, gap, sep, source, gap2, date, tier, comma in itertools.product(
        claims, spaces, separators, sources, spaces, dates, tiers, [",", ", ", ""]
    ):
        line = f"{claim}{gap}{sep}{gap2}{source}{gap2}{date}{comma}{tier}"
        assert parse_citation(line) == _old_parse(line), repr(line)
        checked += 1
    assert checked == 5 * 3 * 4 * 4 * 3 * 3 * 4 * 3


def test_a_future_date_parses():
    assert parse_citation("x — y (2999-01-01), live-URL") is not None


def test_citation_is_frozen():
    c = parse_citation("x — y (2026-01-01), live-URL")
    assert c is not None
    with pytest.raises(AttributeError):
        c.claim = "z"  # type: ignore[misc]
