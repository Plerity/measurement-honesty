"""measurement-honesty: a write-time gate for experiment result records.

Standard library only. See the README for what is and is not checked.
"""

from __future__ import annotations

__version__ = "0.2.0"

from .citation import MAX_CITATION_LENGTH, Citation, parse_citation
from .floor import (
    DEFAULT_MIN_EXPECTED,
    MAX_TRIALS,
    FloorVerdict,
    expected_count,
    floor_verdict,
    zero_is_informative,
)
from .gates import CODES, MeasurementHonestyError, Violation, check_record, validate_record
from .policy import DEFAULT_POLICY, Policy, normalize_metric

__all__ = [
    "CODES",
    "DEFAULT_MIN_EXPECTED",
    "DEFAULT_POLICY",
    "MAX_CITATION_LENGTH",
    "MAX_TRIALS",
    "Citation",
    "FloorVerdict",
    "MeasurementHonestyError",
    "Policy",
    "Violation",
    "__version__",
    "check_record",
    "expected_count",
    "floor_verdict",
    "normalize_metric",
    "parse_citation",
    "validate_record",
    "zero_is_informative",
]
