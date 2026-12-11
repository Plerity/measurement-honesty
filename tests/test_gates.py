"""Tests for the record gates (gates.py)."""

from __future__ import annotations

import dataclasses
from pathlib import Path
import sys

import pytest

from measurement_honesty import (
    CODES,
    DEFAULT_POLICY,
    MeasurementHonestyError,
    Policy,
    Violation,
    check_record,
    validate_record,
)


def pending(**over):
    base = {
        "title": "pending row",
        "status": "pending_measurement",
        "confidence_tier": "pending-measurement",
        "measurement_window": "PENDING: not yet measured",
        "expected_outcome": "benchmark: about 2x form to meeting",
    }
    base.update(over)
    return base


def measured(**over):
    base = {
        "title": "measured row",
        "status": "measured",
        "confidence_tier": "internal-measured",
        "measurement_window": "2026-08 (30d)",
        "sample_size": 120,
        "sample_unit": "asks",
        "measured_outcome": "14 reviews (11.7%)",
    }
    base.update(over)
    return base


def codes(record, **kw):
    return [v.code for v in check_record(record, **kw)]


# -- clean records ----------------------------------------------------------


def test_clean_pending_and_measured_records_pass():
    assert check_record(pending()) == []
    assert check_record(measured()) == []
    validate_record(pending())
    validate_record(measured())


@pytest.mark.parametrize("status", ["measured", "resolved"])
def test_both_measured_statuses_pass_with_a_measured_tier(status):
    assert codes(measured(status=status)) == []


@pytest.mark.parametrize("tier", ["internal-measured", "vendor-sourced", "live-URL"])
def test_every_measured_tier_is_accepted_for_a_measured_status(tier):
    assert codes(measured(confidence_tier=tier)) == []


def test_extra_keys_are_ignored():
    assert codes(measured(owner="someone", tags=["a"])) == []


def test_hypothesis_and_archived_need_only_a_window_and_vocabulary():
    for status in ("hypothesis", "archived"):
        record = {"status": status, "confidence_tier": "pending-measurement", "measurement_window": "n/a"}
        assert codes(record) == []


def test_archived_with_zero_sample_passes():
    record = measured(status="archived", sample_size=0, sample_unit="conversions", measurement_window="withdrawn")
    assert codes(record) == []


@pytest.mark.parametrize("awaiting", ["pending_measurement", "running"])
def test_interim_read_below_floor_keeps_the_record_awaiting(awaiting):
    record = pending(
        status=awaiting,
        sample_size=0,
        sample_unit="completions",
        measured_outcome="Interim: 0 completions, floor not reached, no verdict",
        measurement_window="2026-11-06 to 2027-02-04",
    )
    assert codes(record) == []


# -- MH001 window -----------------------------------------------------------


@pytest.mark.parametrize("window", [None, "", "   ", 5, ["2026"]])
def test_missing_or_blank_window_is_refused(window):
    record = pending(measurement_window=window)
    assert codes(record) == ["MH001"]
    with pytest.raises(MeasurementHonestyError, match="measurement_window"):
        validate_record(record)


def test_absent_window_key_is_refused():
    record = pending()
    del record["measurement_window"]
    assert codes(record) == ["MH001"]


def test_window_is_required_for_every_status():
    for status in sorted(DEFAULT_POLICY.statuses):
        record = {"status": status, "confidence_tier": "pending-measurement"}
        assert "MH001" in codes(record)


# -- MH002 / MH003 vocabulary ------------------------------------------------


@pytest.mark.parametrize("status", [None, "", "done", "Measured", 3, ["measured"]])
def test_unknown_status_is_refused(status):
    found = check_record(pending(status=status))
    assert [v.code for v in found] == ["MH002"]
    assert found[0].field == "status"


@pytest.mark.parametrize("tier", [None, "", "anecdotal", "Internal-Measured", 1, ["internal-measured"], {"a": 1}])
def test_unknown_tier_is_refused(tier):
    found = check_record(measured(confidence_tier=tier))
    assert [v.code for v in found] == ["MH003"]


def test_unknown_status_skips_status_dependent_gates():
    record = {"status": "done", "confidence_tier": "internal-measured", "measurement_window": "w"}
    assert codes(record) == ["MH002"]


def test_unknown_tier_skips_the_tier_against_status_gate():
    assert codes(measured(confidence_tier="made-up")) == ["MH003"]


# -- MH004 / MH005 sample size ----------------------------------------------


@pytest.mark.parametrize("status", ["measured", "resolved"])
def test_measured_without_sample_size_is_refused(status):
    record = measured(status=status)
    del record["sample_size"]
    assert codes(record) == ["MH004"]
    with pytest.raises(MeasurementHonestyError, match="sample_size"):
        validate_record(record)


def test_none_sample_size_counts_as_missing():
    assert codes(measured(sample_size=None)) == ["MH004"]


@pytest.mark.parametrize("size", [-5, -1])
def test_negative_sample_size_is_refused(size):
    record = measured(sample_size=size)
    assert codes(record) == ["MH005"]
    with pytest.raises(MeasurementHonestyError, match="non-negative"):
        validate_record(record)


@pytest.mark.parametrize("size", [True, False])
def test_bool_is_not_a_sample_size(size):
    assert codes(measured(sample_size=size)) == ["MH005"]


@pytest.mark.parametrize("size", [12.0, 12.5, "12", [12], {"n": 12}])
def test_non_integer_sample_size_is_refused(size):
    assert codes(measured(sample_size=size)) == ["MH005"]


def test_zero_sample_size_is_a_valid_count():
    assert codes(measured(sample_size=0)) == []


def test_sample_size_is_not_required_while_awaiting():
    assert codes(pending()) == []


@pytest.mark.parametrize("status", sorted(DEFAULT_POLICY.statuses - DEFAULT_POLICY.measured_statuses))
@pytest.mark.parametrize("size", [True, -5, 1.5, "abc", [1]])
def test_a_present_sample_size_must_be_a_count_on_a_non_measured_status(status, size):
    record = {
        "status": status,
        "confidence_tier": "pending-measurement",
        "measurement_window": "w",
        "expected_outcome": "e",
        "sample_size": size,
    }
    assert codes(record) == ["MH005"]


@pytest.mark.parametrize("status", ["running", "pending_measurement", "hypothesis", "archived"])
def test_a_valid_sample_size_is_accepted_on_a_non_measured_status(status):
    record = pending(status=status, sample_size=0)
    assert codes(record) == []


# -- MH006 / MH007 ------------------------------------------------------------


@pytest.mark.parametrize("unit", [None, "", "  ", 4])
def test_measured_without_sample_unit_is_refused(unit):
    assert codes(measured(sample_unit=unit)) == ["MH006"]


@pytest.mark.parametrize("outcome", [None, "", "\n\t ", 0])
def test_measured_without_outcome_text_is_refused(outcome):
    assert codes(measured(measured_outcome=outcome)) == ["MH007"]


# -- MH008 pre-registered expectation ----------------------------------------


@pytest.mark.parametrize("status", ["pending_measurement", "running"])
@pytest.mark.parametrize("expected", [None, "", "   "])
def test_awaiting_without_expected_outcome_is_refused(status, expected):
    record = pending(status=status, expected_outcome=expected)
    assert codes(record) == ["MH008"]
    with pytest.raises(MeasurementHonestyError, match="expected_outcome"):
        validate_record(record)


def test_hypothesis_does_not_need_an_expectation():
    record = {"status": "hypothesis", "confidence_tier": "pending-measurement", "measurement_window": "w"}
    assert "MH008" not in codes(record)


def test_measured_record_does_not_need_an_expectation():
    assert "MH008" not in codes(measured())


# -- MH009 tier against status ------------------------------------------------


@pytest.mark.parametrize("status", ["measured", "resolved"])
def test_measured_with_pending_tier_is_refused(status):
    record = measured(status=status, confidence_tier="pending-measurement")
    assert codes(record) == ["MH009"]
    with pytest.raises(MeasurementHonestyError, match="pending-measurement"):
        validate_record(record)


def test_awaiting_status_may_use_a_measured_tier():
    assert codes(pending(confidence_tier="vendor-sourced")) == []


# -- check_record returns everything -------------------------------------------


def test_two_violations_message_names_the_one_other_code():
    record = measured(sample_size=None, sample_unit="")
    with pytest.raises(MeasurementHonestyError) as info:
        validate_record(record)
    assert str(info.value).endswith("(and 1 more: MH006)")
    assert [v.code for v in info.value.violations] == ["MH004", "MH006"]


def test_a_single_violation_message_has_no_more_suffix():
    with pytest.raises(MeasurementHonestyError) as info:
        validate_record(measured(sample_size=None))
    assert "(and " not in str(info.value)


def test_check_record_reports_every_violation_in_one_call():
    record = {"status": "measured", "confidence_tier": "pending-measurement"}
    assert codes(record) == ["MH001", "MH009", "MH004", "MH006", "MH007"]


def test_check_record_on_an_empty_mapping():
    assert codes({}) == ["MH002", "MH003", "MH001"]


def test_validate_record_lists_all_violations_on_the_exception():
    record = {"status": "measured", "confidence_tier": "pending-measurement"}
    with pytest.raises(MeasurementHonestyError) as info:
        validate_record(record)
    assert [v.code for v in info.value.violations] == ["MH001", "MH009", "MH004", "MH006", "MH007"]
    assert "and 4 more" in str(info.value)
    assert "MH004" in str(info.value)
    assert str(info.value).startswith("MH001 missing-window")


def test_measurement_honesty_error_is_a_value_error():
    assert issubclass(MeasurementHonestyError, ValueError)


def test_violation_has_stable_code_name_and_field():
    (v,) = check_record(pending(measurement_window=""))
    assert isinstance(v, Violation)
    assert (v.code, v.name, v.field) == ("MH001", "missing-window", "measurement_window")
    assert str(v).startswith("MH001 missing-window: ")


def test_codes_table_is_sequential_and_names_are_unique():
    assert list(CODES) == [f"MH{i:03d}" for i in range(1, len(CODES) + 1)]
    assert len(set(CODES.values())) == len(CODES)
    assert CODES["MH001"] == "missing-window"


def test_every_code_can_be_produced():
    produced = set()
    strict = Policy(allowed_categories=frozenset({"a"}), disallowed_evidence_metrics=frozenset({"open_rate"}))
    samples = [
        {},
        measured(sample_size=None),
        measured(sample_size=-1),
        measured(sample_unit=""),
        measured(measured_outcome=""),
        pending(expected_outcome=""),
        measured(confidence_tier="pending-measurement"),
        measured(category="zzz"),
        measured(evidence_metric="open_rate"),
        measured(evidence_metric=5),
    ]
    for sample in samples:
        produced.update(codes(sample, policy=strict))
    assert produced == set(CODES)


def test_codes_table_cannot_be_modified():
    with pytest.raises(TypeError):
        CODES["MH099"] = "x"  # type: ignore[index]


def test_codes_are_part_of_the_public_api():
    import measurement_honesty

    assert "CODES" in measurement_honesty.__all__
    for name in measurement_honesty.__all__:
        assert hasattr(measurement_honesty, name), name


def test_version_matches_pyproject():
    import measurement_honesty

    text = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{measurement_honesty.__version__}"' in text


def test_violation_messages_quote_values_briefly():
    found = check_record(pending(status="x" * 1_000_000))
    assert [v.code for v in found] == ["MH002"]
    assert len(found[0].message) < 600
    assert "..." in found[0].message


def test_a_quoted_value_is_at_most_80_characters():
    from measurement_honesty.gates import _short

    assert _short("x" * 1000) == "'" + "x" * 76 + "..."
    assert len(_short("x" * 1000)) == 80
    assert _short("x" * 78) == repr("x" * 78) and len(_short("x" * 78)) == 80  # exactly 80 is kept whole
    assert len(_short("x" * 79)) == 80  # 81 characters of repr are cut to 80
    assert _short("x" * 79).endswith("...")


def test_violation_message_survives_a_value_that_cannot_be_repr_d():
    deep: list = []
    for _ in range(50_000):
        deep = [deep]
    found = check_record(pending(status=deep))
    assert [v.code for v in found] == ["MH002"]
    assert "<list>" in found[0].message
    # repr() of an int is refused above the interpreter's digit limit (0 means no limit, and then the
    # long repr is simply shortened like any other value).
    limit = getattr(sys, "get_int_max_str_digits", lambda: 4300)()
    huge = 10 ** (limit + 1 if limit else 5000)
    found = check_record(pending(status=huge))
    assert [v.code for v in found] == ["MH002"]
    assert ("<int>" if limit else "...") in found[0].message


# -- every violation names the field it is about ----------------------------------

FIELD_POLICY = Policy(allowed_categories=frozenset({"a"}), disallowed_evidence_metrics=frozenset({"open_rate"}))
FIELD_OF = {
    "MH001": "measurement_window",
    "MH002": "status",
    "MH003": "confidence_tier",
    "MH004": "sample_size",
    "MH005": "sample_size",
    "MH006": "sample_unit",
    "MH007": "measured_outcome",
    "MH008": "expected_outcome",
    "MH009": "confidence_tier",
    "MH010": "category",
    "MH011": "evidence_metric",
    "MH012": "evidence_metric",
}
FIELD_SAMPLES = [
    ("MH001", pending(measurement_window="")),
    ("MH002", pending(status="done")),
    ("MH003", measured(confidence_tier="anecdotal")),
    ("MH004", measured(sample_size=None)),
    ("MH005", measured(sample_size=-1)),
    ("MH006", measured(sample_unit="")),
    ("MH007", measured(measured_outcome="")),
    ("MH008", pending(expected_outcome="")),
    ("MH009", measured(confidence_tier="pending-measurement")),
    ("MH010", measured(category="zzz")),
    ("MH011", measured(evidence_metric="open_rate")),
    ("MH012", measured(evidence_metric=5)),
]


def test_the_field_table_covers_every_code():
    assert set(FIELD_OF) == set(CODES) == {code for code, _ in FIELD_SAMPLES}


@pytest.mark.parametrize("code, record", FIELD_SAMPLES, ids=[code for code, _ in FIELD_SAMPLES])
def test_every_violation_names_its_field(code, record):
    found = [v for v in check_record(record, policy=FIELD_POLICY) if v.code == code]
    assert len(found) == 1
    assert found[0].field == FIELD_OF[code]


def test_a_violation_cannot_be_changed_after_it_is_made():
    violation = check_record(pending(measurement_window=""))[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        violation.code = "MH999"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        violation.field = "status"  # type: ignore[misc]


# -- what counts as text ---------------------------------------------------------

INVISIBLE = [
    chr(0x200B),  # zero-width space (Cf)
    chr(0x200D),  # zero-width joiner (Cf)
    chr(0xFEFF),  # byte order mark / zero-width no-break space (Cf)
    chr(0x200E),  # left-to-right mark (Cf)
    chr(0xAD),  # soft hyphen (Cf)
    chr(0x2800),  # braille blank
    chr(0x3164),  # Hangul filler
    chr(0),  # NUL (Cc)
    chr(0xA0),  # no-break space (Zs)
    chr(0x3000),  # ideographic space (Zs)
    chr(0x2003),  # em space (Zs)
    chr(0x2028),  # line separator (Zl)
    chr(0x2029),  # paragraph separator (Zp)
    "\t\n\r",
    chr(0x200B) + chr(0x2800) + " " + chr(0x3164),
]


@pytest.mark.parametrize("blank", INVISIBLE, ids=lambda s: "-".join(f"{ord(c):04X}" for c in s))
@pytest.mark.parametrize(
    "field, make, expected_code",
    [
        ("measurement_window", pending, "MH001"),
        ("expected_outcome", pending, "MH008"),
        ("sample_unit", measured, "MH006"),
        ("measured_outcome", measured, "MH007"),
    ],
)
def test_invisible_characters_are_not_text(blank, field, make, expected_code):
    assert codes(make(**{field: blank})) == [expected_code]


@pytest.mark.parametrize("text", [chr(0x200B) + "n/a", " a ", chr(0x2800) + "x" + chr(0x3164), "é"])
def test_text_with_a_visible_character_is_accepted(text):
    assert codes(pending(measurement_window=text)) == []


@pytest.mark.parametrize("bad", [None, [], "text", 5, [("status", "measured")]])
def test_non_mapping_record_raises_type_error(bad):
    with pytest.raises(TypeError):
        check_record(bad)
    with pytest.raises(TypeError):
        validate_record(bad)


def test_check_record_does_not_modify_the_record():
    record = measured(sample_size=None)
    snapshot = dict(record)
    check_record(record)
    assert record == snapshot


# -- policy overrides ----------------------------------------------------------


def test_custom_vocabulary_replaces_the_default():
    policy = Policy(
        statuses=frozenset({"draft", "live", "done"}),
        measured_statuses=frozenset({"done"}),
        awaiting_statuses=frozenset({"live"}),
        tiers=frozenset({"ours", "theirs", "none"}),
        measured_tiers=frozenset({"ours", "theirs"}),
    )
    assert codes(measured(status="done", confidence_tier="ours"), policy=policy) == []
    assert codes(measured(status="measured"), policy=policy) == ["MH002", "MH003"]
    live = {"status": "live", "confidence_tier": "none", "measurement_window": "w"}
    assert codes(live, policy=policy) == ["MH008"]
    done_none = measured(status="done", confidence_tier="none")
    assert codes(done_none, policy=policy) == ["MH009"]


def test_categories_are_not_checked_by_default():
    assert codes(measured(category="anything at all")) == []


def test_allowed_categories_gate():
    policy = Policy(allowed_categories=frozenset({"email", "landing_page"}))
    assert codes(measured(category="email"), policy=policy) == []
    assert codes(measured(), policy=policy) == []
    assert codes(measured(category=None), policy=policy) == []
    found = check_record(measured(category="not_a_real_category"), policy=policy)
    assert [v.code for v in found] == ["MH010"]
    assert "category" in found[0].message
    with pytest.raises(MeasurementHonestyError, match="category"):
        validate_record(measured(category="not_a_real_category"), policy=policy)


@pytest.mark.parametrize("category", ["", 3, ["email"]])
def test_allowed_categories_rejects_blank_or_non_text(category):
    policy = Policy(allowed_categories=frozenset({"email"}))
    assert codes(measured(category=category), policy=policy) == ["MH010"]


def test_empty_allowed_categories_refuses_any_category_but_not_none():
    policy = Policy(allowed_categories=frozenset())
    assert codes(measured(category="x"), policy=policy) == ["MH010"]
    assert codes(measured(), policy=policy) == []


def test_disallowed_evidence_metrics_are_off_by_default():
    assert codes(measured(evidence_metric="open_rate")) == []


def test_disallowed_evidence_metric_string_and_list():
    policy = Policy(disallowed_evidence_metrics=frozenset({"open_rate"}))
    assert codes(measured(evidence_metric="click_rate"), policy=policy) == []
    assert codes(measured(evidence_metric="open_rate"), policy=policy) == ["MH011"]
    assert codes(measured(evidence_metric=" Open_Rate "), policy=policy) == ["MH011"]
    assert codes(measured(evidence_metric=["click_rate", "open_rate"]), policy=policy) == ["MH011"]
    assert codes(measured(evidence_metric=("reply_rate",)), policy=policy) == []
    assert codes(measured(), policy=policy) == []


def test_disallowed_metric_message_names_the_metric():
    policy = Policy(disallowed_evidence_metrics=frozenset({"Open_Rate"}))
    (v,) = check_record(measured(evidence_metric="open_rate"), policy=policy)
    assert "open_rate" in v.message
    assert v.field == "evidence_metric"


FULLWIDTH_OPEN_RATE = "".join(chr(ord(c) + 0xFEE0) for c in "open") + chr(0xFF3F) + "".join(
    chr(ord(c) + 0xFEE0) for c in "rate"
)


@pytest.mark.parametrize(
    "spelling",
    ["open rate", "open-rate", "Open  Rate", "OPEN_RATE", " open_rate ", "open\trate", "open - rate", FULLWIDTH_OPEN_RATE],
)
def test_metric_spellings_that_differ_only_in_separators_or_case_match(spelling):
    policy = Policy(disallowed_evidence_metrics=frozenset({"open_rate"}))
    assert codes(measured(evidence_metric=spelling), policy=policy) == ["MH011"]
    assert codes(measured(evidence_metric=[spelling]), policy=policy) == ["MH011"]


def test_the_policy_side_is_normalised_the_same_way():
    policy = Policy(disallowed_evidence_metrics=frozenset({"Open Rate"}))
    assert codes(measured(evidence_metric="open-rate"), policy=policy) == ["MH011"]


@pytest.mark.parametrize("spelling", ["openrate", "open.rate", "open_rate" + chr(0x200B), "opens", "open_rates"])
def test_other_spellings_are_not_matched(spelling):
    policy = Policy(disallowed_evidence_metrics=frozenset({"open_rate"}))
    assert codes(measured(evidence_metric=spelling), policy=policy) == []


def test_tuple_containing_a_disallowed_metric_is_flagged():
    policy = Policy(disallowed_evidence_metrics=frozenset({"open_rate"}))
    assert codes(measured(evidence_metric=("reply_rate", "open_rate")), policy=policy) == ["MH011"]


@pytest.mark.parametrize(
    "value",
    [{"open_rate"}, frozenset({"open_rate"}), {"name": "open_rate"}, 5, 1.5, True, b"open_rate", [["open_rate"]], ["a", 5], ("a", None)],
)
def test_unreadable_evidence_metric_is_a_violation(value):
    policy = Policy(disallowed_evidence_metrics=frozenset({"open_rate"}))
    found = check_record(measured(evidence_metric=value), policy=policy)
    assert [v.code for v in found] == ["MH012"]
    assert (found[0].name, found[0].field) == ("invalid-evidence-metric", "evidence_metric")


@pytest.mark.parametrize("value", [None, [], (), ""])
def test_absent_or_empty_evidence_metric_is_not_a_violation(value):
    policy = Policy(disallowed_evidence_metrics=frozenset({"open_rate"}))
    assert codes(measured(evidence_metric=value), policy=policy) == []
    assert codes(measured(), policy=policy) == []


def test_evidence_metric_is_not_read_without_a_policy_list():
    assert codes(measured(evidence_metric={"a"})) == []


def test_category_and_metric_violations_name_their_code_and_field():
    policy = Policy(allowed_categories=frozenset({"a"}), disallowed_evidence_metrics=frozenset({"m"}))
    found = check_record(measured(category="b", evidence_metric="m"), policy=policy)
    assert [(v.code, v.name, v.field) for v in found] == [
        ("MH010", "invalid-category", "category"),
        ("MH011", "disallowed-evidence-metric", "evidence_metric"),
    ]


def test_policy_does_not_leak_between_calls():
    strict = Policy(allowed_categories=frozenset({"a"}))
    assert codes(measured(category="b"), policy=strict) == ["MH010"]
    assert codes(measured(category="b")) == []


def test_default_policy_is_used_when_none_is_passed():
    assert check_record(measured(), policy=None) == check_record(measured(), policy=DEFAULT_POLICY)
