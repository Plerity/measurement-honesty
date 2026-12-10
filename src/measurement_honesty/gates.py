"""Write-time gates for result records.

A *record* is a mapping describing one experiment, campaign or offer test.
These gates check its **structure**: that a measured result says how many
observations it rests on, that every record says over which window it was
measured, that a record still waiting for its measurement wrote down what it
expected first, and that the status and the confidence tier do not contradict
each other. They do not check that any number is true.

Record fields that are read (any other key is ignored):

``status``, ``confidence_tier``, ``measurement_window``, ``sample_size``,
``sample_unit``, ``measured_outcome``, ``expected_outcome``, and, only when the
policy asks for it, ``category`` and ``evidence_metric``.

A text field counts as present when it holds at least one visible character:
a character that is not white space, not a control or format character
(Unicode categories ``Cc``, ``Cf``) and not a space or line or paragraph
separator (``Zs``, ``Zl``, ``Zp``), and not one of the two blank-looking
letters U+2800 and U+3164. Other invisible characters are not recognised.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any
import unicodedata

from .policy import DEFAULT_POLICY, Policy, normalize_metric

# == Codes ==

#: Stable violation codes and their short names. A code is never reused for a
#: different check, so it is safe to match on in other tools.
CODES: Mapping[str, str] = MappingProxyType(
    {
        "MH001": "missing-window",
        "MH002": "invalid-status",
        "MH003": "invalid-tier",
        "MH004": "missing-sample-size",
        "MH005": "invalid-sample-size",
        "MH006": "missing-sample-unit",
        "MH007": "missing-measured-outcome",
        "MH008": "missing-expected-outcome",
        "MH009": "tier-contradicts-status",
        "MH010": "invalid-category",
        "MH011": "disallowed-evidence-metric",
        "MH012": "invalid-evidence-metric",
    }
)

#: Longest ``repr`` of a record value that a violation message will quote.
_QUOTE_LIMIT = 80

# Characters that look like text but show nothing.
_INVISIBLE_CATEGORIES = frozenset({"Cc", "Cf", "Zs", "Zl", "Zp"})
_INVISIBLE_LETTERS = frozenset({chr(0x2800), chr(0x3164)})


# == Result types ==


class MeasurementHonestyError(ValueError):
    """Raised by :func:`validate_record` when a record breaks a gate.

    ``violations`` holds every violation found in the record, in the order the
    gates run. The message describes the first one and names the rest.
    """

    def __init__(self, message: str, violations: tuple[Violation, ...] = ()) -> None:
        super().__init__(message)
        self.violations = violations


@dataclass(frozen=True)
class Violation:
    """One broken gate.

    Attributes:
        code: stable identifier such as ``MH001``.
        name: short name of the gate such as ``missing-window``.
        field: the record field the violation is about.
        message: what is missing or wrong, and why it matters.
    """

    code: str
    name: str
    field: str
    message: str

    def __str__(self) -> str:
        return f"{self.code} {self.name}: {self.message}"


def _violation(code: str, field: str, message: str) -> Violation:
    return Violation(code=code, name=CODES[code], field=field, message=message)


# == Helpers ==


def _short(value: object) -> str:
    """Return a ``repr`` of ``value`` that is safe and short enough to quote."""
    try:
        text = repr(value)
    except (RecursionError, ValueError):  # very deep nesting, or an int with too many digits
        return f"<{type(value).__name__}>"
    if len(text) > _QUOTE_LIMIT:
        return text[: _QUOTE_LIMIT - 3] + "..."
    return text


def _has_text(value: object) -> bool:
    """Return whether ``value`` is a string with at least one visible character."""
    if not isinstance(value, str):
        return False
    return any(
        not ch.isspace() and ch not in _INVISIBLE_LETTERS and unicodedata.category(ch) not in _INVISIBLE_CATEGORIES
        for ch in value
    )


def _metric_names(value: object) -> list[str] | None:
    """Return the metric names in ``value``, or ``None`` if it is not a string or a list of strings."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)) and all(isinstance(item, str) for item in value):
        return list(value)
    return None


# == Gates ==


def check_record(record: Mapping[str, Any], *, policy: Policy | None = None) -> list[Violation]:
    """Return every gate the record breaks (an empty list when it is clean).

    Unlike :func:`validate_record` this does not stop at the first problem, so
    one call tells the author everything to fix. A gate that depends on a field
    that is itself invalid is skipped, not guessed at: with an unknown status
    the status-dependent gates cannot run, and with an unknown tier the
    tier-against-status gate cannot run.

    Raises:
        TypeError: when ``record`` is not a mapping.
    """
    if not isinstance(record, Mapping):
        raise TypeError(f"record must be a mapping, got {type(record).__name__}")
    pol = DEFAULT_POLICY if policy is None else policy
    found: list[Violation] = []

    # Status and tier must come from the vocabulary.
    status = record.get("status")
    status_ok = isinstance(status, str) and status in pol.statuses
    if not status_ok:
        found.append(
            _violation(
                "MH002",
                "status",
                f"status {_short(status)} is not recognised; it must be one of {sorted(pol.statuses)}. "
                "Without a known status the gates that depend on it cannot run.",
            )
        )
    tier = record.get("confidence_tier")
    tier_ok = isinstance(tier, str) and tier in pol.tiers
    if not tier_ok:
        found.append(
            _violation(
                "MH003",
                "confidence_tier",
                f"confidence_tier {_short(tier)} is not recognised; it must be one of {sorted(pol.tiers)}. "
                "The tier says where a figure came from, so it cannot be left out or invented.",
            )
        )

    # Optional vocabulary and evidence checks.
    if pol.allowed_categories is not None:
        category = record.get("category")
        if category is not None and (not isinstance(category, str) or category not in pol.allowed_categories):
            found.append(
                _violation(
                    "MH010",
                    "category",
                    f"category {_short(category)} is not in the allowed set {sorted(pol.allowed_categories)}. "
                    "Leave category out if it does not apply.",
                )
            )
    if pol.disallowed_evidence_metrics:
        raw_metric = record.get("evidence_metric")
        names = _metric_names(raw_metric)
        if raw_metric is not None and names is None:
            found.append(
                _violation(
                    "MH012",
                    "evidence_metric",
                    f"evidence_metric {_short(raw_metric)} must be a string or a list of strings, so it "
                    "cannot be checked against the policy's excluded metrics.",
                )
            )
        else:
            bad = sorted({normalize_metric(n) for n in names or ()} & pol.disallowed_evidence_metrics)
            if bad:
                found.append(
                    _violation(
                        "MH011",
                        "evidence_metric",
                        f"evidence_metric {bad} is excluded by the policy "
                        f"({sorted(pol.disallowed_evidence_metrics)}). Judge the result on a metric the "
                        "policy accepts.",
                    )
                )

    # Every record states its window. A figure with no window cannot be placed
    # in time: it cannot be compared with another period, checked against
    # changes made during it, or aged out when it goes stale. A record that is
    # not measured yet states why instead, so its absence is explained.
    if not _has_text(record.get("measurement_window")):
        found.append(
            _violation(
                "MH001",
                "measurement_window",
                "measurement_window is required: state the window the result was measured over or, "
                "for a record that is not measured yet, why it is not measured yet. A result with no "
                "window cannot be compared with another period or checked for overlapping changes.",
            )
        )

    measured = status_ok and status in pol.measured_statuses

    # A measured claim cannot carry a placeholder tier.
    if measured and tier_ok and tier not in pol.measured_tiers:
        found.append(
            _violation(
                "MH009",
                "confidence_tier",
                f"status {_short(status)} claims a measured outcome but confidence_tier {_short(tier)} is "
                f"not a measured tier ({sorted(pol.measured_tiers)}). Either the record is measured and "
                "needs a tier that says where the figure came from, or it is not measured yet and its "
                "status is wrong.",
            )
        )

    # A measured claim states how much data it rests on, and a sample size
    # that is present must be a count whatever the status.
    size = record.get("sample_size")
    if size is None:
        if measured:
            found.append(
                _violation(
                    "MH004",
                    "sample_size",
                    f"status {_short(status)} claims a measured outcome but sample_size is missing. A "
                    "verdict without an n cannot be weighed against chance variation; give sample_size "
                    "(the denominator the result is a share of) and sample_unit.",
                )
            )
    elif not isinstance(size, int) or isinstance(size, bool) or size < 0:
        found.append(
            _violation(
                "MH005",
                "sample_size",
                f"sample_size must be a non-negative integer, got {_short(size)} "
                f"({type(size).__name__}). A bool, a float or a text number is not a count.",
            )
        )
    if measured:
        if not _has_text(record.get("sample_unit")):
            found.append(
                _violation(
                    "MH006",
                    "sample_unit",
                    "sample_unit is required for a measured outcome (for example 'emails_sent', "
                    "'page_views', 'sessions'). A count without a unit does not say what was counted.",
                )
            )
        if not _has_text(record.get("measured_outcome")):
            found.append(
                _violation(
                    "MH007",
                    "measured_outcome",
                    f"status {_short(status)} requires a non-empty measured_outcome: say what was observed.",
                )
            )

    # A record still waiting for its measurement pre-registers its expectation,
    # so the eventual result is judged against a number chosen before it was
    # seen. Without one, any result can be explained afterwards.
    if status_ok and status in pol.awaiting_statuses and not _has_text(record.get("expected_outcome")):
        found.append(
            _violation(
                "MH008",
                "expected_outcome",
                f"status {_short(status)} is awaiting a measurement, so expected_outcome is required: write "
                "down the expected value first (for example '400 sends x 2% benchmark rate = 8 expected "
                "clicks') so the result is judged against a number chosen before it was seen.",
            )
        )

    return found


def validate_record(record: Mapping[str, Any], *, policy: Policy | None = None) -> None:
    """Raise :class:`MeasurementHonestyError` if the record breaks any gate.

    The message describes the first violation and lists the codes of the rest;
    the exception's ``violations`` attribute holds all of them. Use
    :func:`check_record` to get the violations without an exception.

    Raises:
        MeasurementHonestyError: the record breaks at least one gate.
        TypeError: ``record`` is not a mapping.
    """
    found = check_record(record, policy=policy)
    if not found:
        return
    message = str(found[0])
    if len(found) > 1:
        rest = ", ".join(v.code for v in found[1:])
        message += f" (and {len(found) - 1} more: {rest})"
    raise MeasurementHonestyError(message, tuple(found))
