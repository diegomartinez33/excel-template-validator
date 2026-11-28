"""The rule engine and the reconciliation of derived values.

Each check type is a small function with one job. The engine walks the rules
declared in ``rules.yaml``, resolves each one against the template spec, and
collects findings.

One design decision is worth stating because it affects how usable the output
is: **checks do not cascade.** A cell that is empty is reported once, by the
``required`` check, and the range and numeric checks skip it. A cell holding text
where a number belongs is reported once, by ``numeric``, and the range check
skips it. Without this, a single blank cell produces four findings from four
rules, the report balloons, and the reader stops reading it. The rule that owns a
condition is the only one that reports it.
"""

from __future__ import annotations

from typing import Any

from .config import Config, ReconciliationRule, Rule
from .model import Finding
from .workbook import Submission


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


# ---------------------------------------------------------------------------
# Targets: resolving a rule to the concrete cells it applies to
# ---------------------------------------------------------------------------


def _targets(rule: Rule, submission: Submission) -> list[tuple[str, str | None, Any, str | None]]:
    """Resolve a rule to a list of (variable, row_key, value, cell) tuples."""
    sheet = submission.spec.sheet(rule.sheet)
    out: list[tuple[str, str | None, Any, str | None]] = []

    if sheet.kind == "fields":
        for field_name in rule.fields or []:
            value, cell = submission.field_value(rule.sheet, field_name)
            out.append((field_name, None, value, cell))
        return out

    for variable in rule.columns or []:
        for row_key in submission.keys_present(rule.sheet):
            value, cell = submission.cell_value(rule.sheet, variable, row_key)
            out.append((variable, row_key, value, cell))
    return out


# ---------------------------------------------------------------------------
# Check implementations
# ---------------------------------------------------------------------------


def _check_required(rule: Rule, submission: Submission) -> list[Finding]:
    findings = []
    for variable, row_key, value, cell in _targets(rule, submission):
        if _blank(value):
            findings.append(
                Finding(
                    source_file=submission.name,
                    rule_id=rule.id,
                    severity=rule.severity,
                    message=f"{variable} is required but was left empty",
                    sheet=rule.sheet,
                    cell=cell,
                    row_key=row_key,
                    variable=variable,
                    observed=None,
                    expected="a value",
                )
            )
    return findings


def _check_numeric(rule: Rule, submission: Submission) -> list[Finding]:
    findings = []
    for variable, row_key, value, cell in _targets(rule, submission):
        if _blank(value):
            continue  # owned by the required check
        if not _is_number(value):
            findings.append(
                Finding(
                    source_file=submission.name,
                    rule_id=rule.id,
                    severity=rule.severity,
                    message=f"{variable} must be a number but holds {value!r}",
                    sheet=rule.sheet,
                    cell=cell,
                    row_key=row_key,
                    variable=variable,
                    observed=value,
                    expected="a number",
                )
            )
    return findings


def _check_range(rule: Rule, submission: Submission) -> list[Finding]:
    lo, hi = rule.param("min"), rule.param("max")
    findings = []
    for variable, row_key, value, cell in _targets(rule, submission):
        if _blank(value) or not _is_number(value):
            continue  # owned by required / numeric
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            bound = f"between {lo} and {hi}" if lo is not None and hi is not None else (
                f"at least {lo}" if lo is not None else f"at most {hi}"
            )
            findings.append(
                Finding(
                    source_file=submission.name,
                    rule_id=rule.id,
                    severity=rule.severity,
                    message=f"{variable} is {value}, which is outside the accepted range ({bound})",
                    sheet=rule.sheet,
                    cell=cell,
                    row_key=row_key,
                    variable=variable,
                    observed=value,
                    expected=bound,
                )
            )
    return findings


def _check_codelist(rule: Rule, submission: Submission) -> list[Finding]:
    allowed = [str(a) for a in rule.param("allowed", [])]
    findings = []
    for variable, row_key, value, cell in _targets(rule, submission):
        if _blank(value):
            continue
        if str(value).strip() not in allowed:
            findings.append(
                Finding(
                    source_file=submission.name,
                    rule_id=rule.id,
                    severity=rule.severity,
                    message=f"{variable} is {value!r}, which is not in the accepted code list",
                    sheet=rule.sheet,
                    cell=cell,
                    row_key=row_key,
                    variable=variable,
                    observed=value,
                    expected=f"one of {', '.join(allowed)}",
                )
            )
    return findings


def _check_sum_equals(rule: Rule, submission: Submission) -> list[Finding]:
    """Cross-field check: a reported total must equal the sum of its parts."""
    total_col = rule.param("total")
    parts = rule.param("parts", [])
    tol = float(rule.param("tolerance", 0.0))
    findings = []

    for row_key in submission.keys_present(rule.sheet):
        total, total_cell = submission.cell_value(rule.sheet, total_col, row_key)
        part_values = [submission.cell_value(rule.sheet, p, row_key)[0] for p in parts]

        if _blank(total) or not _is_number(total):
            continue
        if any(_blank(v) or not _is_number(v) for v in part_values):
            continue  # the component cells have their own findings

        expected = sum(part_values)
        if abs(total - expected) > tol:
            findings.append(
                Finding(
                    source_file=submission.name,
                    rule_id=rule.id,
                    severity=rule.severity,
                    message=(
                        f"reported {total_col} is {total} but {' + '.join(parts)} is {expected} "
                        f"(difference {total - expected:+g})"
                    ),
                    sheet=rule.sheet,
                    cell=total_cell,
                    row_key=row_key,
                    variable=total_col,
                    observed=total,
                    expected=expected,
                )
            )
    return findings


def _check_cohort_progression(rule: Rule, submission: Submission) -> list[Finding]:
    """Plausibility check across row keys rather than within a row.

    A simplified stand-in for the age and age-cohort consistency checks a real
    collection applies: a cohort does not normally grow as it moves up through
    education levels, so a large increase is worth a human looking at it.
    """
    column = rule.param("column")
    order = [str(k) for k in rule.param("order", [])]
    max_increase = float(rule.param("max_increase_pct", 0.0))
    findings = []

    for lower, higher in zip(order, order[1:]):
        low_value, _ = submission.cell_value(rule.sheet, column, lower)
        high_value, high_cell = submission.cell_value(rule.sheet, column, higher)
        if not _is_number(low_value) or not _is_number(high_value) or low_value <= 0:
            continue
        increase_pct = (high_value - low_value) / low_value * 100.0
        if increase_pct > max_increase:
            findings.append(
                Finding(
                    source_file=submission.name,
                    rule_id=rule.id,
                    severity=rule.severity,
                    message=(
                        f"{column} at {higher} ({high_value:g}) exceeds {lower} ({low_value:g}) "
                        f"by {increase_pct:.1f} percent, above the {max_increase:g} percent threshold"
                    ),
                    sheet=rule.sheet,
                    cell=high_cell,
                    row_key=higher,
                    variable=column,
                    observed=high_value,
                    expected=f"at most {low_value * (1 + max_increase / 100):.0f}",
                )
            )
    return findings


CHECKS = {
    "required": _check_required,
    "numeric": _check_numeric,
    "range": _check_range,
    "codelist": _check_codelist,
    "sum_equals": _check_sum_equals,
    "cohort_progression": _check_cohort_progression,
}


# ---------------------------------------------------------------------------
# Reconciliation
# ---------------------------------------------------------------------------


def reconcile(rec: ReconciliationRule, submission: Submission) -> list[Finding]:
    """Recompute a derived value and compare it against the template's own result.

    This is the check that finds a broken template rather than a broken
    submission. If the independently recomputed value and the workbook's cached
    formula result disagree, one of the two is wrong, and that is worth knowing
    before the number is published.
    """
    if not submission.cached_values_available:
        return []  # already reported once, at structural level

    tol = float(rec.param("tolerance", 0.0))
    out_sheet, out_col = rec.output["sheet"], rec.output["column"]
    findings = []

    for row_key in submission.keys_present(out_sheet):
        reported, cell = submission.cell_value(out_sheet, out_col, row_key)
        inputs = [submission.cell_value(i["sheet"], i["column"], row_key)[0] for i in rec.inputs]
        written = submission.formula_text(out_sheet, out_col, row_key)

        # A reconciliation compares the template's formula against an independent
        # recomputation. If the cell holds a literal, the formula the template was
        # distributed with has been overwritten, which is a different problem with
        # a different remedy: report that, and leave the value itself to the
        # cross-field rules that own it. Reporting both would say one thing twice.
        if not (isinstance(written, str) and written.startswith("=")):
            findings.append(
                Finding(
                    source_file=submission.name,
                    rule_id="REC_FORMULA_REPLACED",
                    severity="warning",
                    message=(
                        f"{out_col} holds a pasted value rather than the formula the template was "
                        f"distributed with, so it cannot be reconciled against the methodology"
                    ),
                    sheet=out_sheet,
                    cell=cell,
                    row_key=row_key,
                    variable=out_col,
                    observed=reported,
                    expected="a formula",
                )
            )
            continue

        if not _is_number(reported) or any(not _is_number(v) for v in inputs):
            continue

        if rec.method == "sum":
            expected = sum(inputs)
        elif rec.method == "ratio":
            numerator, denominator = inputs
            if denominator == 0:
                findings.append(
                    Finding(
                        source_file=submission.name,
                        rule_id=rec.id,
                        severity="warning",
                        message=f"{out_col} cannot be recomputed: the denominator is zero",
                        sheet=out_sheet,
                        cell=cell,
                        row_key=row_key,
                        variable=out_col,
                        observed=reported,
                    )
                )
                continue
            expected = numerator / denominator
        else:  # pragma: no cover - guarded at config load
            continue

        if abs(reported - expected) > tol:
            formula = submission.formula_text(out_sheet, out_col, row_key)
            findings.append(
                Finding(
                    source_file=submission.name,
                    rule_id=rec.id,
                    severity=rec.severity,
                    message=(
                        f"the template reports {out_col} as {reported:g} but recomputing it from the raw "
                        f"entries gives {expected:g}. The formula in the workbook is {formula!r}. "
                        f"Either the formula or the methodology is wrong."
                    ),
                    sheet=out_sheet,
                    cell=cell,
                    row_key=row_key,
                    variable=out_col,
                    observed=reported,
                    expected=round(expected, 6),
                )
            )
    return findings


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def validate(submission: Submission, config: Config) -> list[Finding]:
    """Run every declared rule and reconciliation against one submission."""
    findings: list[Finding] = []
    for rule in config.rules:
        check = CHECKS[rule.check]
        findings.extend(check(rule, submission))
    for rec in config.reconciliation:
        findings.extend(reconcile(rec, submission))
    return findings
