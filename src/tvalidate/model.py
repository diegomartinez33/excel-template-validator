"""Record types shared across the pipeline.

Two record types carry everything the pipeline produces:

``Finding``      one thing that is wrong, or suspicious, about one cell.
``Observation``  one accepted value, with enough provenance to trace it back.

Both are flat and frozen on purpose. Findings are written as CSV rows rather than
log lines so that they can be counted, grouped by country or rule, and diffed
between runs. A validation system whose output is a console log cannot answer
"which rule fires most often across submissions", and that question is how a rule
set gets improved between collection cycles.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Any


@dataclass(frozen=True)
class Finding:
    """One validation finding, located as precisely as the check allows."""

    source_file: str
    rule_id: str
    severity: str  # "error" | "warning" | "info"
    message: str
    sheet: str | None = None
    cell: str | None = None
    row_key: str | None = None  # e.g. "ISCED 2"
    variable: str | None = None  # e.g. "male"
    observed: Any = None
    expected: Any = None

    def as_row(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Observation:
    """One value accepted into the consolidated database, with its provenance.

    The consolidated output is long rather than wide: one row per value, not one
    row per country with a column per variable. Long format survives the addition
    of a new variable or a new year without a schema change, and it lets every
    single value carry its own provenance and its own flags, which a wide table
    cannot do.
    """

    country_code: str | None
    survey_year: Any
    row_key: str
    variable: str
    value: Any
    sheet: str
    cell: str
    source_file: str
    template_version: Any
    ingested_at: str
    flags: str = ""  # semicolon-separated rule ids that fired as warnings

    def as_row(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FileResult:
    """Everything the pipeline produced for a single submission."""

    source_file: str
    findings: list[Finding] = field(default_factory=list)
    observations: list[Observation] = field(default_factory=list)
    readable: bool = True
    accepted: bool = False

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]
