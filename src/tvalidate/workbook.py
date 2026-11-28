"""Reading a submission, and checking its shape before reading any value.

The single most important idea in this module is that the workbook is opened
**twice**:

    load_workbook(path, data_only=False)  ->  the formulas as written
    load_workbook(path, data_only=True)   ->  the last values Excel calculated

openpyxl does not evaluate formulas. The second read returns the cached results
that Excel stored the last time it recalculated and saved the file. Having both
is what makes reconciliation possible: the cached result is what the template
told the country, and recomputing it independently from the raw entries tells us
whether the template was right. Without the pair, a wrong formula is invisible,
because the only number available is the one the wrong formula produced.

It also introduces a failure mode worth naming: if a workbook was generated
programmatically and never opened by Excel, there are no cached values and the
second read returns None for every formula cell. That is not a corrupt file and
it is not a bad submission, but it does mean the derived values cannot be
checked, and the run has to say so rather than silently skip the reconciliation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .config import SheetSpec, TemplateSpec
from .model import Finding


class WorkbookUnreadable(Exception):
    """The file could not be opened as a workbook at all."""


@dataclass
class Submission:
    """One opened submission, addressable by sheet, variable and row key."""

    path: Path
    spec: TemplateSpec
    _formulas: Any
    _values: Any
    row_keys: dict[str, dict[str, int]] = field(default_factory=dict)
    cached_values_available: bool = True

    @property
    def name(self) -> str:
        return self.path.name

    # -- addressing ------------------------------------------------------

    def field_value(self, sheet_name: str, field_name: str) -> tuple[Any, str]:
        """Return (value, cell) for a METADATA-style single cell."""
        sheet = self.spec.sheet(sheet_name)
        if sheet.kind != "fields" or not sheet.cells or field_name not in sheet.cells:
            raise KeyError(f"{sheet_name}.{field_name} is not a declared field")
        cell = sheet.cells[field_name]
        return self._values[sheet_name][cell].value, cell

    def cell_value(self, sheet_name: str, variable: str, row_key: str) -> tuple[Any, str | None]:
        """Return (cached value, cell) for a table cell identified by its row key.

        The cached value is used rather than the formula text because it is the
        number the respondent and any downstream reader actually sees.
        """
        sheet = self.spec.sheet(sheet_name)
        row = self.row_keys.get(sheet_name, {}).get(row_key)
        if row is None:
            return None, None
        cell = sheet.cell_for(variable, row)
        return self._values[sheet_name][cell].value, cell

    def formula_text(self, sheet_name: str, variable: str, row_key: str) -> Any:
        """Return the formula as written, or the literal value if there is none."""
        sheet = self.spec.sheet(sheet_name)
        row = self.row_keys.get(sheet_name, {}).get(row_key)
        if row is None:
            return None
        return self._formulas[sheet_name][sheet.cell_for(variable, row)].value

    def keys_present(self, sheet_name: str) -> list[str]:
        return list(self.row_keys.get(sheet_name, {}))


def _index_row_keys(ws, sheet: SheetSpec) -> dict[str, int]:
    """Map the row key printed in the key column to its row number.

    Row keys are read rather than assumed. A submission that inserted a row, or
    reordered the levels, is still processed correctly, and a submission that
    renamed one produces a clear structural finding instead of silently shifting
    every value by one row. Addressing data by position alone is how off-by-one
    errors reach a published database.
    """
    found: dict[str, int] = {}
    for row in sheet.data_rows:
        raw = ws[f"{sheet.key_column}{row}"].value
        if raw is None:
            continue
        found[str(raw).strip()] = row
    return found


def open_submission(path: Path, spec: TemplateSpec) -> tuple[Submission, list[Finding]]:
    """Open a submission and validate its structure.

    Returns the submission and any structural findings. Raises
    ``WorkbookUnreadable`` if the file cannot be opened, which the caller turns
    into a finding of its own so that one unreadable file does not end the batch.
    """
    path = Path(path)
    try:
        formulas = load_workbook(path, data_only=False)
        values = load_workbook(path, data_only=True)
    except (InvalidFileException, KeyError, OSError, ValueError, Exception) as exc:  # noqa: BLE001
        # Deliberately broad: a submission arrives as an opaque file from an
        # external party, and the failure modes of a damaged or mislabelled
        # workbook are not enumerable. The caller records it and moves on.
        raise WorkbookUnreadable(f"{path.name}: {type(exc).__name__}: {exc}") from exc

    findings: list[Finding] = []

    missing = [name for name in spec.sheets if name not in values.sheetnames]
    if missing:
        for name in missing:
            findings.append(
                Finding(
                    source_file=path.name,
                    rule_id="STRUCT_SHEET_MISSING",
                    severity="error",
                    message=f"required sheet {name!r} is not present in the workbook",
                    sheet=name,
                    expected="present",
                    observed="absent",
                )
            )
        # Without the sheets there is nothing to read; return early with the
        # structural findings so the caller reports them rather than crashing.
        return (
            Submission(path=path, spec=spec, _formulas=formulas, _values=values),
            findings,
        )

    row_keys: dict[str, dict[str, int]] = {}
    for name, sheet in spec.sheets.items():
        if sheet.kind != "table":
            continue
        row_keys[name] = _index_row_keys(values[name], sheet)

        present = set(row_keys[name])
        expected = set(spec.expected_keys)
        for key in sorted(expected - present):
            findings.append(
                Finding(
                    source_file=path.name,
                    rule_id="STRUCT_ROW_MISSING",
                    severity="error",
                    message=f"expected row {key!r} is not reported on sheet {name!r}",
                    sheet=name,
                    row_key=key,
                    expected="present",
                    observed="absent",
                )
            )
        for key in sorted(present - expected):
            findings.append(
                Finding(
                    source_file=path.name,
                    rule_id="STRUCT_ROW_UNKNOWN",
                    severity="warning",
                    message=f"row {key!r} on sheet {name!r} is not part of the expected reporting breakdown",
                    sheet=name,
                    row_key=key,
                    observed=key,
                )
            )

    submission = Submission(
        path=path,
        spec=spec,
        _formulas=formulas,
        _values=values,
        row_keys=row_keys,
    )

    # Does this workbook carry cached formula results at all?
    submission.cached_values_available = _has_cached_results(submission, spec)
    if not submission.cached_values_available:
        findings.append(
            Finding(
                source_file=path.name,
                rule_id="STRUCT_NOT_RECALCULATED",
                severity="warning",
                message=(
                    "the workbook contains formulas but no cached results, so it appears never to have been "
                    "recalculated and saved by a spreadsheet application. Derived values cannot be reconciled."
                ),
            )
        )

    return submission, findings


def _has_cached_results(submission: Submission, spec: TemplateSpec) -> bool:
    """True if at least one formula cell carries a cached result."""
    saw_formula = False
    for name, sheet in spec.sheets.items():
        if sheet.kind != "table":
            continue
        for key in submission.keys_present(name):
            for variable in sheet.columns or {}:
                written = submission.formula_text(name, variable, key)
                if isinstance(written, str) and written.startswith("="):
                    saw_formula = True
                    cached, _ = submission.cell_value(name, variable, key)
                    if cached is not None:
                        return True
    # No formulas at all is fine: nothing needs recalculating.
    return not saw_formula
