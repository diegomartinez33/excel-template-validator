"""Generate the fixture submissions used by the tests and the demo run.

The fixtures are generated rather than committed as binaries so that the test
data is reviewable: what makes each fixture invalid is visible here as a line of
Python, not hidden inside a .xlsx nobody opens.

The important technique in this file is ``xlsxwriter.write_formula(..., value=)``.
It writes a formula together with the cached result a spreadsheet application
would have stored. That is what makes the reconciliation check demonstrable: a
fixture can carry a formula whose cached result is confidently wrong, which is
exactly the situation a real collection has to detect, and which is invisible if
you only ever read one of the two.

Run:  python scripts/make_fixtures.py
"""

from __future__ import annotations

from pathlib import Path

import xlsxwriter
from openpyxl import Workbook

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "fixtures"

LEVELS = ["ISCED 1", "ISCED 2", "ISCED 3"]

# A plausible, internally consistent baseline return. Every fixture is this with
# exactly one thing changed, so each test isolates a single rule.
BASELINE = {
    "metadata": {
        "country_code": "COL",
        "country_name": "Colombia",
        "survey_year": 2026,
        "template_version": "2026.1",
        "respondent": "Oficina de Estadistica",
    },
    "enrolment": {  # level -> (male, female)
        "ISCED 1": (512_400, 498_100),
        "ISCED 2": (431_800, 428_600),
        "ISCED 3": (318_200, 331_900),
    },
    "teachers": {
        "ISCED 1": 36_100,
        "ISCED 2": 31_500,
        "ISCED 3": 24_800,
    },
}


def _numeric(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _deep_copy(data: dict) -> dict:
    return {
        "metadata": dict(data["metadata"]),
        "enrolment": {k: tuple(v) for k, v in data["enrolment"].items()},
        "teachers": dict(data["teachers"]),
    }


def write_workbook(
    path: Path,
    data: dict,
    *,
    skip_sheets: tuple[str, ...] = (),
    skip_levels: tuple[str, ...] = (),
    total_override: dict[str, object] | None = None,
    ptr_row_offset: int = 0,
) -> None:
    """Write one submission.

    skip_sheets      omit these sheets entirely (structural failure)
    skip_levels      omit these rows (structural failure)
    total_override   write a literal value into the total column instead of a formula,
                     which is what happens when a respondent pastes over the formula
    ptr_row_offset   make the ratio formula point at the wrong teachers row, and
                     cache the result that wrong formula would produce. This is the
                     off-by-one a template picks up when a row is inserted.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    book = xlsxwriter.Workbook(str(path))
    bold = book.add_format({"bold": True})

    levels = [lv for lv in LEVELS if lv not in skip_levels]

    if "METADATA" not in skip_sheets:
        ws = book.add_worksheet("METADATA")
        ws.write(0, 0, "Field", bold)
        ws.write(0, 1, "Value", bold)
        for i, key in enumerate(
            ["country_code", "country_name", "survey_year", "template_version", "respondent"]
        ):
            ws.write(1 + i, 0, key.replace("_", " ").title())
            value = data["metadata"].get(key)
            if value is not None:
                ws.write(1 + i, 1, value)

    if "ENROLMENT" not in skip_sheets:
        ws = book.add_worksheet("ENROLMENT")
        ws.write(0, 0, "Enrolment by level and sex", bold)
        for col, title in enumerate(["Level", "Male", "Female", "Total"]):
            ws.write(1, col, title, bold)
        for i, level in enumerate(levels):
            row = 2 + i
            male, female = data["enrolment"][level]
            ws.write(row, 0, level)
            ws.write(row, 1, male)
            ws.write(row, 2, female)
            if total_override and level in total_override:
                ws.write(row, 3, total_override[level])
            else:
                # When a component is not numeric the formula cannot evaluate, and
                # what a spreadsheet application actually stores is an error value.
                # Caching that rather than nothing is both valid and realistic.
                if _numeric(male) and _numeric(female):
                    cached = male + female
                else:
                    cached = "#VALUE!"
                ws.write_formula(row, 3, f"=B{row + 1}+C{row + 1}", None, cached)

    if "TEACHERS" not in skip_sheets:
        ws = book.add_worksheet("TEACHERS")
        ws.write(0, 0, "Teaching staff by level", bold)
        for col, title in enumerate(["Level", "Teachers"]):
            ws.write(1, col, title, bold)
        for i, level in enumerate(levels):
            ws.write(2 + i, 0, level)
            ws.write(2 + i, 1, data["teachers"][level])

    if "INDICATORS" not in skip_sheets:
        ws = book.add_worksheet("INDICATORS")
        ws.write(0, 0, "Derived indicators", bold)
        for col, title in enumerate(["Level", "Pupil-teacher ratio"]):
            ws.write(1, col, title, bold)
        for i, level in enumerate(levels):
            row = 2 + i
            male, female = data["enrolment"][level]
            teachers = data["teachers"][level]

            # The teachers row this formula actually points at.
            target = row + 1 + ptr_row_offset
            ws.write(row, 0, level)

            # Cache the value the formula as written would produce, including when
            # it points at the wrong row or at an empty cell.
            offset_level = levels[target - 3] if 0 <= target - 3 < len(levels) else None
            divisor = data["teachers"][offset_level] if offset_level else None

            # The numerator is whatever actually ends up in the total column, so a
            # pasted-over total propagates into the indicator exactly as it would
            # in a real workbook.
            if total_override and level in total_override:
                numerator = total_override[level]
                male, female = (numerator, 0) if _numeric(numerator) else (numerator, None)

            if not (_numeric(male) and _numeric(female)):
                cached = "#VALUE!"  # the error propagates from the enrolment total
            elif not divisor:
                cached = "#DIV/0!"  # the formula points past the end of the table
            else:
                cached = (male + female) / divisor
            ws.write_formula(row, 1, f"=ENROLMENT!D{row + 1}/TEACHERS!B{target}", None, cached)

    book.close()


def write_without_cached_values(path: Path, data: dict) -> None:
    """Write a workbook whose formulas carry no cached results.

    openpyxl cannot store cached formula results, which makes it the natural way
    to produce this fixture: it is exactly what a workbook generated by a script
    and never opened in Excel looks like.
    """
    book = Workbook()
    ws = book.active
    ws.title = "METADATA"
    ws["A1"], ws["B1"] = "Field", "Value"
    for i, key in enumerate(["country_code", "country_name", "survey_year", "template_version", "respondent"]):
        ws[f"A{2 + i}"] = key.replace("_", " ").title()
        ws[f"B{2 + i}"] = data["metadata"][key]

    ws = book.create_sheet("ENROLMENT")
    ws["A2"], ws["B2"], ws["C2"], ws["D2"] = "Level", "Male", "Female", "Total"
    for i, level in enumerate(LEVELS):
        row = 3 + i
        male, female = data["enrolment"][level]
        ws[f"A{row}"], ws[f"B{row}"], ws[f"C{row}"] = level, male, female
        ws[f"D{row}"] = f"=B{row}+C{row}"

    ws = book.create_sheet("TEACHERS")
    ws["A2"], ws["B2"] = "Level", "Teachers"
    for i, level in enumerate(LEVELS):
        ws[f"A{3 + i}"], ws[f"B{3 + i}"] = level, data["teachers"][level]

    ws = book.create_sheet("INDICATORS")
    ws["A2"], ws["B2"] = "Level", "Pupil-teacher ratio"
    for i, level in enumerate(LEVELS):
        row = 3 + i
        ws[f"A{row}"] = level
        ws[f"B{row}"] = f"=ENROLMENT!D{row}/TEACHERS!B{row}"

    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)


def build_all(out: Path = OUT) -> list[Path]:
    """Write every fixture and return their paths."""
    out.mkdir(parents=True, exist_ok=True)
    for existing in out.glob("*.xlsx"):
        existing.unlink()
    written: list[Path] = []

    def add(path: Path) -> None:
        written.append(path)

    # 1. Clean submission. Everything passes, every derived value reconciles.
    write_workbook(out / "valid_COL_2026.xlsx", BASELINE)
    add(out / "valid_COL_2026.xlsx")

    # 2. Structural: a required sheet is absent.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "BRA"
    d["metadata"]["country_name"] = "Brazil"
    write_workbook(out / "missing_sheet_BRA_2026.xlsx", d, skip_sheets=("TEACHERS",))
    add(out / "missing_sheet_BRA_2026.xlsx")

    # 3. Structural: an expected reporting row is absent.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "PRY"
    d["metadata"]["country_name"] = "Paraguay"
    write_workbook(out / "missing_row_PRY_2026.xlsx", d, skip_levels=("ISCED 3",))
    add(out / "missing_row_PRY_2026.xlsx")

    # 4. Cross-field: a hardcoded total that does not equal male + female. This is
    #    what happens when a respondent overwrites the formula with a pasted value.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "PER"
    d["metadata"]["country_name"] = "Peru"
    write_workbook(out / "total_mismatch_PER_2026.xlsx", d, total_override={"ISCED 2": 900_000})
    add(out / "total_mismatch_PER_2026.xlsx")

    # 5. Value: a negative enrolment figure.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "ARG"
    d["metadata"]["country_name"] = "Argentina"
    d["enrolment"]["ISCED 3"] = (-318_200, 331_900)
    write_workbook(out / "negative_enrolment_ARG_2026.xlsx", d)
    add(out / "negative_enrolment_ARG_2026.xlsx")

    # 6. Value: text where a number belongs.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "BOL"
    d["metadata"]["country_name"] = "Bolivia"
    d["enrolment"]["ISCED 2"] = ("n/a", 428_600)
    write_workbook(out / "text_in_numeric_BOL_2026.xlsx", d)
    add(out / "text_in_numeric_BOL_2026.xlsx")

    # 7. Metadata: an unrecognised country code and a missing respondent.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "XXX"
    d["metadata"]["country_name"] = "Unknown"
    d["metadata"]["respondent"] = None
    write_workbook(out / "bad_metadata_XXX_2026.xlsx", d)
    add(out / "bad_metadata_XXX_2026.xlsx")

    # 8. THE RECONCILIATION FIXTURE. The ratio formula points one row too far down
    #    the teachers table, so it divides each level's enrolment by the next
    #    level's teacher count. Every number in the workbook is internally
    #    consistent with the formula as written, so no ordinary validation rule
    #    fires. Only recomputing the indicator independently reveals it.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "CHL"
    d["metadata"]["country_name"] = "Chile"
    write_workbook(out / "formula_offbyone_CHL_2026.xlsx", d, ptr_row_offset=1)
    add(out / "formula_offbyone_CHL_2026.xlsx")

    # 9. Plausibility only: an implausible but internally consistent ratio. Every
    #    formula is correct and reconciles; the number itself is the problem. This
    #    submission is accepted with the value carrying a flag, because the decision
    #    about it belongs to a human.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "ECU"
    d["metadata"]["country_name"] = "Ecuador"
    d["teachers"]["ISCED 1"] = 5_600  # gives a ratio of about 180
    write_workbook(out / "implausible_ratio_ECU_2026.xlsx", d)
    add(out / "implausible_ratio_ECU_2026.xlsx")

    # 10. Plausibility only: a cohort that grows between levels.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "URY"
    d["metadata"]["country_name"] = "Uruguay"
    d["enrolment"]["ISCED 2"] = (800_000, 790_000)
    d["teachers"]["ISCED 2"] = 52_000
    write_workbook(out / "cohort_growth_URY_2026.xlsx", d)
    add(out / "cohort_growth_URY_2026.xlsx")

    # 11. Formulas present but never recalculated: derived values cannot be checked.
    d = _deep_copy(BASELINE)
    d["metadata"]["country_code"] = "MEX"
    d["metadata"]["country_name"] = "Mexico"
    write_without_cached_values(out / "not_recalculated_MEX_2026.xlsx", d)
    add(out / "not_recalculated_MEX_2026.xlsx")

    # 12. Not a workbook at all. Proves the batch survives one unreadable file.
    (out / "corrupt_VEN_2026.xlsx").write_bytes(b"This is not a workbook. It is a renamed text file.\n")
    add(out / "corrupt_VEN_2026.xlsx")

    return written


if __name__ == "__main__":
    paths = build_all()
    print(f"Wrote {len(paths)} fixtures to {OUT}/")
    for p in paths:
        print(f"  {p.name}")
