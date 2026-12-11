"""The vocabulary a record is checked against.

A :class:`Policy` names the statuses and confidence tiers a record may use and
says which of them make a *measured* claim and which are still *awaiting* a
measurement. The default policy, :data:`DEFAULT_POLICY`, is one small
vocabulary that works for experiments, campaigns and offer tests; replace it
with your own when your lifecycle uses other words.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import re
import unicodedata

# == Default vocabulary ==

STATUS_HYPOTHESIS = "hypothesis"
STATUS_RUNNING = "running"
STATUS_PENDING_MEASUREMENT = "pending_measurement"
STATUS_MEASURED = "measured"
STATUS_RESOLVED = "resolved"
STATUS_ARCHIVED = "archived"

TIER_INTERNAL = "internal-measured"
TIER_VENDOR = "vendor-sourced"
TIER_LIVE_URL = "live-URL"
TIER_PENDING = "pending-measurement"

DEFAULT_STATUSES: frozenset[str] = frozenset(
    {
        STATUS_HYPOTHESIS,
        STATUS_RUNNING,
        STATUS_PENDING_MEASUREMENT,
        STATUS_MEASURED,
        STATUS_RESOLVED,
        STATUS_ARCHIVED,
    }
)

#: Statuses in which a record claims to hold a measured result.
DEFAULT_MEASURED_STATUSES: frozenset[str] = frozenset({STATUS_MEASURED, STATUS_RESOLVED})

#: Statuses in which a record is still waiting for its measurement.
DEFAULT_AWAITING_STATUSES: frozenset[str] = frozenset({STATUS_RUNNING, STATUS_PENDING_MEASUREMENT})

#: Where a figure came from: your own measurement, a vendor's published figure,
#: or a fact read from a named URL on a known date. ``pending-measurement`` is
#: the placeholder tier for a record that holds no figure yet.
DEFAULT_TIERS: frozenset[str] = frozenset({TIER_INTERNAL, TIER_VENDOR, TIER_LIVE_URL, TIER_PENDING})

#: Tiers that describe an actual measured magnitude (not the placeholder).
DEFAULT_MEASURED_TIERS: frozenset[str] = frozenset({TIER_INTERNAL, TIER_VENDOR, TIER_LIVE_URL})


_SEPARATORS = re.compile(r"[\s_-]+")


def normalize_metric(name: str) -> str:
    """Return the form in which metric names are compared.

    The name is put through Unicode NFKC (so full-width letters become plain
    ones), case-folded, and every run of white space, underscores and hyphen-minus
    characters (U+002D only, not other dashes) becomes one underscore, so ``Open Rate``, ``open-rate`` and ``open_rate``
    are the same name. Nothing else is changed: abbreviations, other
    punctuation and invisible characters still make names differ.
    """
    folded = unicodedata.normalize("NFKC", name).casefold().strip()
    return _SEPARATORS.sub("_", folded).strip("_")


@dataclass(frozen=True)
class Policy:
    """Vocabulary and options for :func:`~measurement_honesty.check_record`.

    Attributes:
        statuses: every status a record may carry.
        measured_statuses: statuses that claim a measured result. Such a record
            needs a sample size, a sample unit and a measured outcome, and a
            tier from ``measured_tiers``.
        awaiting_statuses: statuses that wait for a measurement. Such a record
            needs an ``expected_outcome`` written before the result is known.
        tiers: every confidence tier a record may carry.
        measured_tiers: the tiers a measured record may use. The tiers outside
            this set (by default ``pending-measurement``) are placeholders.
        allowed_categories: when not ``None``, a record's ``category`` (if it
            has one) must be one of these. ``None`` means the field is not
            checked. A record without a ``category`` is never refused for it.
        disallowed_evidence_metrics: metric names that may not be offered as
            evidence. A record's ``evidence_metric`` (a string, or a list or
            tuple of strings) is compared with these after both go through
            :func:`normalize_metric`; the names are stored in that normalised
            form. Empty by default, which turns the check off.

    Raises:
        ValueError: when the sets contradict each other (a measured status that
            is not a status, a status that is both measured and awaiting, a
            measured tier that is not a tier, or an empty ``statuses`` or
            ``tiers``), or when a name in ``disallowed_evidence_metrics`` is
            empty once normalised (only white space, underscores and hyphens).
        TypeError: when one of the collections is a bare string, or holds
            something that is not a string.
    """

    statuses: frozenset[str] = DEFAULT_STATUSES
    measured_statuses: frozenset[str] = DEFAULT_MEASURED_STATUSES
    awaiting_statuses: frozenset[str] = DEFAULT_AWAITING_STATUSES
    tiers: frozenset[str] = DEFAULT_TIERS
    measured_tiers: frozenset[str] = DEFAULT_MEASURED_TIERS
    allowed_categories: frozenset[str] | None = None
    disallowed_evidence_metrics: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        set_field = object.__setattr__
        for name in ("statuses", "measured_statuses", "awaiting_statuses", "tiers", "measured_tiers"):
            set_field(self, name, _as_frozenset(getattr(self, name), name))
        if self.allowed_categories is not None:
            set_field(self, "allowed_categories", _as_frozenset(self.allowed_categories, "allowed_categories"))
        metrics = _as_frozenset(self.disallowed_evidence_metrics, "disallowed_evidence_metrics")
        blank = sorted(repr(m)[:60] for m in metrics if not normalize_metric(m))
        if blank:
            raise ValueError(
                "disallowed_evidence_metrics holds a name with nothing left once normalised "
                f"(only white space, underscores and hyphens): {blank}"
            )
        set_field(self, "disallowed_evidence_metrics", frozenset(normalize_metric(m) for m in metrics))

        if not self.statuses:
            raise ValueError("Policy.statuses must not be empty")
        if not self.tiers:
            raise ValueError("Policy.tiers must not be empty")
        if not self.measured_statuses <= self.statuses:
            raise ValueError(
                f"measured_statuses not in statuses: {sorted(self.measured_statuses - self.statuses)}"
            )
        if not self.awaiting_statuses <= self.statuses:
            raise ValueError(
                f"awaiting_statuses not in statuses: {sorted(self.awaiting_statuses - self.statuses)}"
            )
        both = self.measured_statuses & self.awaiting_statuses
        if both:
            raise ValueError(f"statuses cannot be both measured and awaiting: {sorted(both)}")
        if not self.measured_tiers <= self.tiers:
            raise ValueError(f"measured_tiers not in tiers: {sorted(self.measured_tiers - self.tiers)}")


def _as_frozenset(value: Iterable[str], name: str) -> frozenset[str]:
    if isinstance(value, str):
        raise TypeError(f"Policy.{name} must be a collection of strings, not one string")
    result = frozenset(value)
    for item in result:
        if not isinstance(item, str):
            raise TypeError(f"Policy.{name} must contain only strings, got {item!r}")
    return result


DEFAULT_POLICY = Policy()
