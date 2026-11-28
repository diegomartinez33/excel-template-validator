"""Regression tests over the fixture submissions.

The design of this suite matters more than its size. Each fixture differs from a
known-good baseline in exactly one respect, and each test asserts that **exactly
the intended rule fires** rather than that "some error was found". That is the
difference between a suite that catches a regression and one that passes while a
rule has silently stopped working.

The case this is really protecting against: a revised formula or a reorganised
template that disables a validation check without changing anything visible. A
test that only asserts "the invalid file was rejected" still passes when the
wrong rule is doing the rejecting.
"""

from __future__ import annotations

import pytest

# fixture file -> (rule ids expected as errors, rule ids expected as warnings)
EXPECTED = {
    "valid_COL_2026.xlsx": (set(), set()),
    "missing_sheet_BRA_2026.xlsx": ({"STRUCT_SHEET_MISSING"}, set()),
    "missing_row_PRY_2026.xlsx": ({"STRUCT_ROW_MISSING"}, set()),
    "total_mismatch_PER_2026.xlsx": ({"ENR_TOTAL_CONSISTENCY"}, {"REC_FORMULA_REPLACED"}),
    "negative_enrolment_ARG_2026.xlsx": ({"ENR_NON_NEGATIVE"}, {"PTR_PLAUSIBLE"}),
    "text_in_numeric_BOL_2026.xlsx": ({"ENR_NUMERIC", "IND_NUMERIC"}, set()),
    "bad_metadata_XXX_2026.xlsx": ({"META_COUNTRY_CODE", "META_REQUIRED"}, set()),
    "formula_offbyone_CHL_2026.xlsx": ({"REC_PUPIL_TEACHER_RATIO", "IND_NUMERIC"}, set()),
    "implausible_ratio_ECU_2026.xlsx": (set(), {"PTR_PLAUSIBLE"}),
    "cohort_growth_URY_2026.xlsx": (set(), {"COHORT_PROGRESSION"}),
    "not_recalculated_MEX_2026.xlsx": (set(), {"STRUCT_NOT_RECALCULATED"}),
    "corrupt_VEN_2026.xlsx": ({"FILE_UNREADABLE"}, set()),
}

ACCEPTED = {
    "valid_COL_2026.xlsx",
    "implausible_ratio_ECU_2026.xlsx",
    "cohort_growth_URY_2026.xlsx",
    "not_recalculated_MEX_2026.xlsx",
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_exactly_the_expected_rules_fire(results, name):
    expected_errors, expected_warnings = EXPECTED[name]
    result = results[name]
    assert {f.rule_id for f in result.errors} == expected_errors, result.errors
    assert {f.rule_id for f in result.warnings} == expected_warnings, result.warnings


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_acceptance_matches_error_free(results, name):
    """A submission is accepted exactly when it has no errors, and only then."""
    result = results[name]
    assert result.accepted is (name in ACCEPTED)
    assert result.accepted == (result.readable and not result.errors)


def test_clean_submission_consolidates_every_value(results):
    result = results["valid_COL_2026.xlsx"]
    # 3 levels x (male, female, total) + 3 x teachers + 3 x ratio
    assert len(result.observations) == 15
    assert all(o.flags == "" for o in result.observations)


def test_rejected_submission_consolidates_nothing(results):
    """Errors block consolidation. A rejected submission contributes no rows."""
    for name, result in results.items():
        if not result.accepted:
            assert result.observations == [], name


def test_warnings_travel_with_the_value(results):
    """An implausible value is consolidated, carrying the flag that fired on it."""
    result = results["implausible_ratio_ECU_2026.xlsx"]
    assert result.accepted
    flagged = [o for o in result.observations if o.flags]
    assert len(flagged) == 1
    assert flagged[0].variable == "pupil_teacher_ratio"
    assert flagged[0].row_key == "ISCED 1"
    assert flagged[0].flags == "PTR_PLAUSIBLE"


def test_every_observation_carries_provenance(results):
    for result in results.values():
        for o in result.observations:
            assert o.source_file
            assert o.sheet and o.cell
            assert o.ingested_at
            assert o.row_key and o.variable


def test_findings_are_located(results):
    """Every value-level finding names the cell it was raised against.

    Structural and file-level findings are exempt: there is no single cell to
    point at when a whole sheet is missing or a file will not open.
    """
    exempt = {"FILE_UNREADABLE", "STRUCT_SHEET_MISSING", "STRUCT_ROW_MISSING", "STRUCT_NOT_RECALCULATED"}
    for result in results.values():
        for f in result.findings:
            if f.rule_id in exempt:
                continue
            assert f.sheet, f
            assert f.cell, f
            assert f.message, f


def test_one_unreadable_file_does_not_stop_the_batch(results):
    """Per-file isolation: the corrupt fixture is reported, the rest still process."""
    assert results["corrupt_VEN_2026.xlsx"].readable is False
    assert results["valid_COL_2026.xlsx"].accepted is True
    assert sum(1 for r in results.values() if r.accepted) == len(ACCEPTED)


class TestReconciliation:
    """The check that finds a broken template rather than a broken submission."""

    def test_offbyone_formula_is_caught(self, results):
        """The headline case.

        Every number in this workbook is consistent with its own formula, so no
        ordinary validation rule fires: the totals add up, nothing is negative,
        nothing is out of range, and the ratios are plausible. The error is only
        visible because the indicator is recomputed independently from the raw
        entries and compared against what the template's formula produced.
        """
        result = results["formula_offbyone_CHL_2026.xlsx"]
        mismatches = [f for f in result.errors if f.rule_id == "REC_PUPIL_TEACHER_RATIO"]
        assert len(mismatches) == 2  # ISCED 1 and ISCED 2; ISCED 3 divides by an empty cell

        first = next(f for f in mismatches if f.row_key == "ISCED 1")
        assert first.observed == pytest.approx(32.0794, rel=1e-3)
        assert first.expected == pytest.approx(27.9917, rel=1e-3)
        # The finding quotes the offending formula, because that is what the person
        # fixing the template needs to see.
        assert "TEACHERS!B4" in first.message

    def test_plausible_values_do_not_hide_a_broken_formula(self, results):
        """The ratios in the off-by-one fixture are all plausible on their own."""
        result = results["formula_offbyone_CHL_2026.xlsx"]
        assert not [f for f in result.findings if f.rule_id == "PTR_PLAUSIBLE"]

    def test_clean_submission_reconciles(self, results):
        result = results["valid_COL_2026.xlsx"]
        assert not [f for f in result.findings if f.rule_id.startswith("REC_")]

    def test_pasted_value_is_reported_once_not_twice(self, results):
        """A total pasted over its formula is one problem, not two.

        The cross-field rule owns the value being wrong. The reconciliation
        reports only that the formula is gone, and does not also re-report the
        arithmetic.
        """
        result = results["total_mismatch_PER_2026.xlsx"]
        assert [f.rule_id for f in result.errors] == ["ENR_TOTAL_CONSISTENCY"]
        assert [f.rule_id for f in result.warnings] == ["REC_FORMULA_REPLACED"]

    def test_uncalculated_workbook_skips_reconciliation_and_says_so(self, results):
        """No cached results means derived values cannot be checked.

        The run must report that rather than silently passing a submission whose
        indicators were never verified.
        """
        result = results["not_recalculated_MEX_2026.xlsx"]
        assert [f.rule_id for f in result.warnings] == ["STRUCT_NOT_RECALCULATED"]
        assert not [f for f in result.findings if f.rule_id.startswith("REC_")]
        # Raw entries are still consolidated; only the derived column is absent.
        assert {o.variable for o in result.observations} == {"male", "female", "teachers"}


class TestIdempotence:
    def test_reprocessing_gives_the_same_findings(self, fixtures, config):
        """A corrected resubmission can be reprocessed without side effects."""
        from tvalidate.cli import process_file

        path = fixtures / "formula_offbyone_CHL_2026.xlsx"
        first = process_file(path, config)
        second = process_file(path, config)
        assert [f.rule_id for f in first.findings] == [f.rule_id for f in second.findings]
        assert [f.message for f in first.findings] == [f.message for f in second.findings]
