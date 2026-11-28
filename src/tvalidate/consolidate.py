"""Turning an accepted submission into rows of the consolidated database.

The output is long rather than wide: one row per value, carrying its own
provenance and its own flags. The practical test of this choice is a question
asked six months later, in November, about a figure ingested in May: with
provenance on the row, it is answered by a filter. Without it, it is answered by
reopening files and reconstructing what happened, which in practice means it is
not answered.

Warnings travel with the value rather than being discarded. A figure that is
possible but implausible belongs in the database flagged, not excluded, because
the decision about it is a human one and the person making it needs the number
in front of them.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .config import Config
from .model import Finding, Observation
from .workbook import Submission


def _flag_index(findings: list[Finding]) -> dict[tuple[str | None, str | None, str | None], list[str]]:
    """Group warning rule ids by the cell they were raised against."""
    index: dict[tuple[str | None, str | None, str | None], list[str]] = {}
    for f in findings:
        if f.severity != "warning":
            continue
        key = (f.sheet, f.row_key, f.variable)
        index.setdefault(key, []).append(f.rule_id)
    return index


def consolidate(submission: Submission, config: Config, findings: list[Finding]) -> list[Observation]:
    """Build the consolidated rows for one submission.

    Called only for submissions with no errors. The caller owns that decision so
    that the acceptance policy lives in one place rather than being implied here.
    """
    spec = config.spec
    ingested_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    flags = _flag_index(findings)

    country_code = _safe_field(submission, "METADATA", "country_code")
    survey_year = _safe_field(submission, "METADATA", "survey_year")
    template_version = _safe_field(submission, "METADATA", "template_version")

    rows: list[Observation] = []
    for sheet_name, sheet in spec.sheets.items():
        if sheet.kind != "table":
            continue
        for row_key in submission.keys_present(sheet_name):
            for variable in sheet.columns or {}:
                value, cell = submission.cell_value(sheet_name, variable, row_key)
                if value is None:
                    continue
                cell_flags = flags.get((sheet_name, row_key, variable), [])
                rows.append(
                    Observation(
                        country_code=str(country_code) if country_code is not None else None,
                        survey_year=survey_year,
                        row_key=row_key,
                        variable=variable,
                        value=value,
                        sheet=sheet_name,
                        cell=cell or "",
                        source_file=submission.name,
                        template_version=template_version,
                        ingested_at=ingested_at,
                        flags=";".join(sorted(cell_flags)),
                    )
                )
    return rows


def _safe_field(submission: Submission, sheet: str, field: str):
    try:
        return submission.field_value(sheet, field)[0]
    except (KeyError, Exception):  # noqa: BLE001 - a damaged sheet must not stop consolidation
        return None
