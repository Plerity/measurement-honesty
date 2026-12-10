"""Parser for a one-line citation.

A figure quoted from somewhere else should say where it came from, when, and
how far to trust it. The line format is::

    <claim> — <source> (<YYYY-MM-DD>), <tier>

for example::

    reply rate about 3% — vendor benchmark report (2026-03-01), vendor-sourced

This module only parses one line you hand it. It does not search free text for
numbers that lack a citation, does not look the source up and does not judge
whether the date is plausible (a future date parses).
"""

from __future__ import annotations

from dataclasses import dataclass
import datetime
import re

from .policy import DEFAULT_POLICY, Policy

#: Longest line :func:`parse_citation` will look at. A longer line is not a
#: citation line; the limit also bounds the time a hostile line can take.
MAX_CITATION_LENGTH = 4096

# The claim ends at the first separator; the source runs to the last
# "(date)" so that a source may itself contain parentheses (the whole line must
# match, so the lazy source still ends at the last one). Separators are runs of
# plain spaces. The lookarounds make each run of spaces belong to exactly one
# place (end of claim, separator gap, end of source), which stops the pattern
# from backtracking through the many ways of splitting a long run of spaces.
_PATTERN = re.compile(
    r"(?P<claim>.+?)(?<![ ])[ ]+(?:—|--)[ ]+(?![ ])(?P<source>.+?)(?<![ ])[ ]+"
    r"\((?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2})\),[ ]*(?P<tier>[^\s,]+)"
)


@dataclass(frozen=True)
class Citation:
    """A parsed citation line."""

    claim: str
    source: str
    date: datetime.date
    tier: str


def parse_citation(line: str, *, policy: Policy | None = None) -> Citation | None:
    """Parse ``line`` as ``<claim> — <source> (<YYYY-MM-DD>), <tier>``.

    The separator after the claim is an em dash or two hyphens, with one or more
    plain spaces on both sides (a tab, a no-break space or a line break does not
    count). When the claim itself contains a separator, the claim ends at the
    first one. The date must be a real calendar date and sits between the source
    and a comma, after at least one space. The tier follows the comma and must be
    one of ``policy.tiers`` (the default policy's tiers when ``policy`` is not
    given); a tier that contains white space or a comma can therefore never
    match. White space around the whole line is ignored.

    Returns ``None`` when the line does not match, the date does not exist
    (such as 2026-02-30), the tier is not in the policy, or the line is longer
    than :data:`MAX_CITATION_LENGTH` characters. It never raises for a bad line.
    """
    if not isinstance(line, str) or len(line) > MAX_CITATION_LENGTH:
        return None
    match = _PATTERN.fullmatch(line.strip())
    if match is None:
        return None
    try:
        date = datetime.date.fromisoformat(match["date"])
    except ValueError:
        return None
    tier = match["tier"]
    pol = DEFAULT_POLICY if policy is None else policy
    if tier not in pol.tiers:
        return None
    claim = match["claim"].strip()
    source = match["source"].strip()
    if not claim or not source:
        return None
    return Citation(claim=claim, source=source, date=date, tier=tier)
