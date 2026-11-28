# Excel template validation and consolidation

Takes a directory of Excel workbooks submitted against a common data collection
template and produces one validated, normalised dataset plus a validation report
per submission.

I wrote this as a worked demonstration of how I would approach automating the
validation and consolidation of spreadsheet-based data returns. The template here
is a simplified education survey (enrolment, teaching staff, and a derived
pupil-teacher ratio) because it needs to be small enough to read in one sitting,
but the structure is the one I would use for a real collection.

```
pip install -r requirements.txt
pip install -e .                         # install the tvalidate package
python scripts/make_fixtures.py          # build 12 example submissions
python -m tvalidate --input fixtures     # validate and consolidate them
python -m pytest                         # 48 tests
```

Output lands in `out/`: `findings.csv`, `consolidated.csv`, a markdown report per
submission in `out/reports/`, and `out/summary.md` across the batch.

---

## The pipeline

1. **Intake.** Each workbook is opened independently. A file that cannot be
   opened at all is recorded and the batch continues.
2. **Structural validation.** Are the expected sheets present? Are the expected
   reporting rows present, and are there unexpected ones? This happens *before*
   any value is read, so a malformed workbook produces a clear diagnosis instead
   of a confusing downstream error.
3. **Cell-level and cross-field validation** against the declared rule set. Every
   finding is a structured record naming the file, sheet, cell, row and variable.
4. **Reconciliation of derived values.** Each indicator is recomputed
   independently from the raw entries and compared against the result the
   workbook's own formula produced.
5. **Consolidation.** Submissions with no errors are written to a long-format
   dataset, one row per value, each row carrying its provenance and any warning
   flags raised against it.
6. **Reporting.** A per-submission report and a batch summary, generated from the
   same findings that drove the accept/reject decision.

---

## Design decisions

### Rules live in configuration, not in code

`config/rules.yaml` declares every rule: which check runs, against which cells,
with which parameters, at which severity. `config/template_spec.yaml` separately
declares where the data sits in the workbook.

The reason is ownership, not elegance. In a real collection, the person who owns a
validation rule is a methodologist, and the person who owns the code is not. If
changing a plausibility threshold or adding a code to a code list requires a
developer, those changes either wait for one or get made in the wrong place. Here
they are a line of YAML that the rule's owner can read, review and change. Only a
genuinely new *kind* of check needs code, and those are rare compared to changes
of threshold and scope.

The configuration is validated on load, and the errors name the offending rule.
That matters more than it sounds: a rule pointing at a column that was renamed
resolves to no cells, fires never, and leaves the run looking clean. A check that
silently stops checking is worse than no check at all, so `config.py` refuses to
load one.

### The workbook is opened twice

This is the technique the whole thing is built around:

```python
load_workbook(path, data_only=False)   # the formulas, as written
load_workbook(path, data_only=True)    # the values Excel last calculated
```

openpyxl does not evaluate formulas. The second read returns the results Excel
cached when it last recalculated and saved. Having both is what makes it possible
to check a *template* rather than only a submission: the cached value is the
number the template told the country, and recomputing it independently from the
raw entries says whether the template was right.

Without the pair, a wrong formula is invisible, because the only number available
is the one the wrong formula produced.

**A worked example.** The fixture `formula_offbyone_CHL_2026.xlsx` has a
pupil-teacher ratio formula that points one row too far down the teachers table,
so each level's enrolment is divided by the next level's teacher count. This is
what a template picks up when somebody inserts a row. Every number in that
workbook is internally consistent: the totals add up, nothing is negative,
nothing is out of range, and all the ratios are plausible. No ordinary validation
rule fires. The reconciliation produces this:

```
| Cell            | Row     | Reported | Expected | Detail                                     |
| INDICATORS!B3   | ISCED 1 | 32.0794  | 27.9917  | the template reports pupil_teacher_ratio   |
|                 |         |          |          | as 32.0794 but recomputing it from the raw |
|                 |         |          |          | entries gives 27.9917. The formula in the  |
|                 |         |          |          | workbook is '=ENROLMENT!D3/TEACHERS!B4'.   |
```

The finding quotes the offending formula, because that is what the person fixing
the template needs to see.

There is a corollary failure mode worth naming. A workbook generated
programmatically and never opened in Excel has no cached values at all, and the
second read returns `None` for every formula cell. That is not corruption and not
a bad submission, but it does mean the derived values cannot be verified. The run
reports it (`STRUCT_NOT_RECALCULATED`), consolidates the raw entries, and leaves
the derived column out, rather than passing a submission whose indicators were
never checked.

### Checks do not cascade

A blank cell is reported once, by the rule that owns blankness. The numeric check
and the range check skip it. Text where a number belongs is reported once, by the
numeric check, and the range check skips it.

Without this, one empty cell produces four findings from four rules, the report
balloons, and the person who has to act on it stops reading. The same principle
settles an overlap between the cross-field total check and the reconciliation: if
a respondent pastes a literal over a formula, the cross-field rule owns the
arithmetic being wrong, and the reconciliation reports only that the formula is
gone (`REC_FORMULA_REPLACED`). Two findings, two different true statements, rather
than one problem reported twice.

### Errors block, warnings travel

An **error** means the value is wrong or unusable, and the submission does not
enter the consolidated database until it is corrected. A **warning** means the
value is possible but implausible: it enters the database carrying a flag, and a
human decides.

The distinction is what keeps a validation system in use. One that treats
everything as fatal gets switched off during a deadline. One that treats
everything as advisory gets ignored.

### Row keys are read, not assumed

The row holding `ISCED 2` is found by reading the key column, not by counting
down from the top. A submission that inserted or reordered a row still processes
correctly, and one that renamed a level produces a clear structural finding
instead of silently shifting every value by one row. Addressing data by position
alone is how off-by-one errors reach a published database.

### Per-file isolation and idempotence

Every submission is processed inside its own exception boundary, so one corrupt
or mislabelled file produces a finding and the batch continues. A pipeline that
stops on the first bad file means problems are discovered one per run, which
during a collection window is the difference between an afternoon and a week.

Runs write deterministic paths and overwrite them, so a corrected resubmission
can be reprocessed without rebuilding the whole database.

### The consolidated output is long, and carries provenance

One row per value — country, year, row key, variable, value — rather than one row
per country with a column per variable. Long format absorbs a new variable or a
new reporting year without a schema change, and it lets each individual value
carry its own provenance and its own flags, which a wide table cannot do.

Each row records the source file, the sheet and cell it came from, the template
version and the ingestion timestamp. The practical test of this is a question
asked in November about a figure ingested in May: with provenance, it is answered
by a filter. Without it, it is answered by reopening files and reconstructing what
happened, which in practice means it is not answered.

### Reports are generated, not assembled

The per-submission report and the quality-control summary are built from the same
findings that drove the accept/reject decision, so the report and the decision
cannot disagree. The checklist is a by-product of the run rather than a document
somebody fills in afterwards.

---

## The fixtures

Each fixture differs from a known-good baseline in exactly one respect, and the
tests assert that **exactly** the intended rules fire — not merely that something
was flagged. A suite that only asserts "the invalid file was rejected" still
passes when the wrong rule is doing the rejecting, which is precisely the
regression worth catching after a template revision.

| Fixture | What is wrong with it | Fires |
| --- | --- | --- |
| `valid_COL_2026` | nothing | — |
| `missing_sheet_BRA_2026` | a required sheet is absent | `STRUCT_SHEET_MISSING` |
| `missing_row_PRY_2026` | an expected reporting row is absent | `STRUCT_ROW_MISSING` |
| `total_mismatch_PER_2026` | a literal pasted over the total formula, and it does not add up | `ENR_TOTAL_CONSISTENCY`, `REC_FORMULA_REPLACED` |
| `negative_enrolment_ARG_2026` | a negative enrolment figure | `ENR_NON_NEGATIVE` |
| `text_in_numeric_BOL_2026` | `n/a` typed into a numeric cell, propagating `#VALUE!` | `ENR_NUMERIC`, `IND_NUMERIC` |
| `bad_metadata_XXX_2026` | unrecognised country code, missing respondent | `META_COUNTRY_CODE`, `META_REQUIRED` |
| `formula_offbyone_CHL_2026` | the indicator formula points at the wrong row | `REC_PUPIL_TEACHER_RATIO`, `IND_NUMERIC` |
| `implausible_ratio_ECU_2026` | a correct but implausible ratio | `PTR_PLAUSIBLE` (warning, accepted) |
| `cohort_growth_URY_2026` | a cohort that grows between levels | `COHORT_PROGRESSION` (warning, accepted) |
| `not_recalculated_MEX_2026` | formulas present, never recalculated | `STRUCT_NOT_RECALCULATED` (warning, accepted) |
| `corrupt_VEN_2026` | not a workbook at all | `FILE_UNREADABLE` |

Fixtures are generated by `scripts/make_fixtures.py` rather than committed as
binaries, so what makes each one invalid is reviewable as a line of Python
instead of hidden inside a file nobody opens.

---

## What this is not

A demonstration, not a production system. It processes submissions sequentially,
writes CSV rather than to a database, has no authentication or user interface, and
the template it validates is far simpler than a real multi-year collection
instrument. The rule engine implements six check types and two reconciliation
methods; a real rule set needs more.

What it does demonstrate is the shape I would build a real one in: declarative
rules owned by the people who own the methodology, structure verified before
values are read, derived values reconciled against an independent recomputation,
failures isolated and located to the cell, and provenance carried through to the
consolidated output.

---

## Layout

```
config/
  template_spec.yaml    where the data sits in the workbook
  rules.yaml            what must be true of it
src/tvalidate/
  config.py             load and check the configuration
  workbook.py           open a submission, validate its structure, address cells
  validate.py           the rule engine and the reconciliation
  consolidate.py        long-format output with provenance
  report.py             per-file reports and the batch summary
  model.py              Finding, Observation, FileResult
  cli.py                the pipeline, with per-file isolation
scripts/make_fixtures.py
tests/
```
