"""Tests for the Policy dataclass (policy.py)."""

from __future__ import annotations

import dataclasses

import pytest

from measurement_honesty import DEFAULT_POLICY, Policy, normalize_metric
from measurement_honesty.policy import (
    DEFAULT_AWAITING_STATUSES,
    DEFAULT_MEASURED_STATUSES,
    DEFAULT_MEASURED_TIERS,
    DEFAULT_STATUSES,
    DEFAULT_TIERS,
)


def test_default_vocabulary():
    assert DEFAULT_STATUSES == {
        "hypothesis",
        "running",
        "pending_measurement",
        "measured",
        "resolved",
        "archived",
    }
    assert DEFAULT_MEASURED_STATUSES == {"measured", "resolved"}
    assert DEFAULT_AWAITING_STATUSES == {"running", "pending_measurement"}
    assert DEFAULT_TIERS == {"internal-measured", "vendor-sourced", "live-URL", "pending-measurement"}
    assert DEFAULT_MEASURED_TIERS == {"internal-measured", "vendor-sourced", "live-URL"}
    assert DEFAULT_POLICY == Policy()
    assert DEFAULT_POLICY.allowed_categories is None
    assert DEFAULT_POLICY.disallowed_evidence_metrics == frozenset()


def test_policy_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        DEFAULT_POLICY.statuses = frozenset({"x"})  # type: ignore[misc]


def test_collections_are_coerced_to_frozensets():
    policy = Policy(
        statuses={"a", "b"},  # type: ignore[arg-type]
        measured_statuses=["a"],  # type: ignore[arg-type]
        awaiting_statuses=("b",),  # type: ignore[arg-type]
        tiers=["t"],  # type: ignore[arg-type]
        measured_tiers=["t"],  # type: ignore[arg-type]
        allowed_categories=["c"],  # type: ignore[arg-type]
    )
    assert policy.statuses == frozenset({"a", "b"})
    assert policy.allowed_categories == frozenset({"c"})
    hash(policy)


def test_metric_names_are_normalised():
    policy = Policy(disallowed_evidence_metrics=frozenset({" Open_Rate "}))
    assert policy.disallowed_evidence_metrics == frozenset({"open_rate"})


@pytest.mark.parametrize(
    "name, normal",
    [
        ("open_rate", "open_rate"),
        ("Open Rate", "open_rate"),
        ("open-rate", "open_rate"),
        ("  OPEN  _ - RATE  ", "open_rate"),
        ("Straße", "strasse"),
        ("", ""),
        ("___", ""),
    ],
)
def test_normalize_metric(name, normal):
    assert normalize_metric(name) == normal


def test_policy_metric_names_use_the_same_normal_form():
    policy = Policy(disallowed_evidence_metrics=frozenset({"Open Rate", "click-through"}))
    assert policy.disallowed_evidence_metrics == frozenset({"open_rate", "click_through"})


def test_measured_status_outside_statuses_is_rejected():
    with pytest.raises(ValueError, match="measured_statuses"):
        Policy(measured_statuses=frozenset({"measured", "ghost"}))


def test_awaiting_status_outside_statuses_is_rejected():
    with pytest.raises(ValueError, match="awaiting_statuses"):
        Policy(awaiting_statuses=frozenset({"ghost"}))


def test_status_cannot_be_measured_and_awaiting():
    with pytest.raises(ValueError, match="both measured and awaiting"):
        Policy(awaiting_statuses=frozenset({"running", "measured"}))


def test_measured_tier_outside_tiers_is_rejected():
    with pytest.raises(ValueError, match="measured_tiers"):
        Policy(measured_tiers=frozenset({"ghost"}))


def test_empty_statuses_or_tiers_are_rejected():
    with pytest.raises(ValueError, match="statuses"):
        Policy(
            statuses=frozenset(),
            measured_statuses=frozenset(),
            awaiting_statuses=frozenset(),
        )
    with pytest.raises(ValueError, match="tiers"):
        Policy(tiers=frozenset(), measured_tiers=frozenset())


def test_sets_that_are_equal_are_accepted():
    # "measured is a subset of statuses" and the like must hold at equality too.
    same = frozenset({"a", "b"})
    policy = Policy(statuses=same, measured_statuses=same, awaiting_statuses=frozenset())
    assert policy.measured_statuses == policy.statuses
    policy = Policy(statuses=same, measured_statuses=frozenset(), awaiting_statuses=same)
    assert policy.awaiting_statuses == policy.statuses
    tiers = frozenset({"t", "u"})
    policy = Policy(tiers=tiers, measured_tiers=tiers)
    assert policy.measured_tiers == policy.tiers


@pytest.mark.parametrize("name", ["", "   ", "_", "___", " - _ - ", "-"])
def test_a_metric_name_that_is_empty_once_normalised_is_rejected(name):
    with pytest.raises(ValueError, match="nothing left"):
        Policy(disallowed_evidence_metrics=frozenset({"open_rate", name}))


def test_the_blank_name_in_the_error_is_quoted_in_at_most_60_characters():
    with pytest.raises(ValueError) as info:
        Policy(disallowed_evidence_metrics=frozenset({"_" * 100}))
    # 60 characters of repr: the opening quote and 59 underscores, then the closing quote of the list item.
    assert str(info.value).endswith(': ["\'' + "_" * 59 + '"]')


def test_a_bare_string_is_not_a_collection():
    with pytest.raises(TypeError):
        Policy(statuses="measured")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Policy(allowed_categories="abc")  # type: ignore[arg-type]


def test_non_string_members_are_rejected():
    with pytest.raises(TypeError):
        Policy(disallowed_evidence_metrics=frozenset({3}))  # type: ignore[arg-type]
