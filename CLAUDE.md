# CLAUDE.md

Context for working in this repository.

## What this is

A demonstration of how to validate and consolidate spreadsheet-based data
returns: a directory of Excel workbooks submitted against a common template goes
in, one normalised dataset plus a validation report per submission comes out.

It is a **portfolio and reference repository**, not a product. That changes what
"good" means here. The explanatory comments and the README are part of the
deliverable, not overhead on top of it. Do not strip them for brevity, and when
you add code, say *why* a non-obvious decision was made rather than restating
what the line does.

## Commands

```bash
pip install -r requirements.txt
pip install -e .                     # makes the src/ package importable
python scripts/make_fixtures.py      # rebuild the 12 fixture workbooks
python -m tvalidate --input fixtures # run the pipeline; output in out/
python -m pytest                     # 48 tests, a couple of seconds
```

Without `pip install -e .`, `python -m tvalidate` fails with "No module named
tvalidate" because the package lives under `src/`. pytest does not need it:
`pyproject.toml` puts `src` and `scripts` on its path.

`out/` and `fixtures/` are generated and git-ignored. `docs/example-output/`
holds three committed copies so the repository is legible on the web without
cloning; **if you change behaviour that alters the reports, regenerate those
three files too**, or the repository starts lying about what it does.

## Layout

```
config/template_spec.yaml   where data sits in the workbook (structure)
config/rules.yaml           what must be true of it (rules + reconciliation)
src/tvalidate/
  config.py                 load and validate the YAML; refuses bad config
  workbook.py               open a submission, structural checks, cell addressing
  validate.py               the rule engine and the reconciliation
  consolidate.py            long-format output with provenance
  report.py                 per-file reports and batch summary
  model.py                  Finding, Observation, FileResult
  cli.py                    the pipeline, with per-file isolation
scripts/make_fixtures.py    generates the fixture workbooks
tests/                      conftest.py, test_config.py, test_pipeline.py
```

## Invariants

These are the decisions the design rests on. Breaking one is a design change, not
a refactor, so raise it rather than doing it silently.

**1. Rules live in YAML, not in Python.** Adding a rule of an existing check type
must require no code change. `validate.py` implements a fixed, small set of check
types; `rules.yaml` decides which run, where, with what parameters, at what
severity. Only a genuinely new *kind* of check justifies touching Python, and
then it needs a `CHECK_TYPES` entry, a validator branch in `config.py` and a test.

**2. The workbook is opened twice.** `data_only=False` gives the formulas as
written; `data_only=True` gives the results the spreadsheet application last
calculated. Keeping both is what makes it possible to check the *template* and
not only the submission: recomputing an indicator independently and comparing it
against the cached formula result is the only way a quietly wrong formula becomes
visible. Never collapse this to a single read.

**3. Checks do not cascade.** One bad cell produces one finding. `required` owns
blankness; `numeric` owns wrong types and skips blanks; `range` skips both. The
cross-field `sum_equals` rule owns a total that does not add up, and the
reconciliation reports only `REC_FORMULA_REPLACED` when a formula was pasted
over. If you add a check, decide which condition it owns and skip the rest.

**4. Errors block, warnings travel.** An error means the submission does not
enter the consolidated dataset. A warning means the value is consolidated
carrying a flag, for a human to judge. The acceptance decision lives in exactly
one place, `cli.process_file`. Do not add a second.

**5. Row keys are read, never assumed.** Rows are located by reading the key
column, not by counting from the top. Addressing by position is how off-by-one
errors reach published data, and `formula_offbyone_CHL_2026` exists to
demonstrate that class of bug.

**6. Per-file isolation.** One unreadable or malformed submission produces a
finding and the batch continues. Any new failure path must stay inside
`process_file`'s exception boundary.

**7. Findings are structured rows, not log lines.** Every value-level finding
names file, sheet, cell, row key and variable, so findings can be grouped and
counted across a batch. `test_findings_are_located` enforces this.

## Fixtures and tests

Each fixture differs from the `BASELINE` in `scripts/make_fixtures.py` in exactly
one respect, and `tests/test_pipeline.py::EXPECTED` asserts the **exact** set of
rule ids that fires for each. That strictness is the point: a suite that asserts
only "the invalid file was rejected" still passes when the wrong rule is doing
the rejecting, which is the regression worth catching after a template revision.

If you add a rule, add a fixture that violates only that rule and add it to
`EXPECTED`. If an existing fixture starts firing an extra rule, that is a
finding about your change, not a test to loosen.

### The xlsxwriter trap

Fixtures are written with `xlsxwriter` because it can store a formula together
with its cached result: `write_formula(row, col, formula, fmt, value)`. That is
what makes reconciliation demonstrable.

**Passing `value=None` produces a workbook openpyxl cannot read** ("invalid
XML"). When a formula could not evaluate, cache the error string a spreadsheet
would actually store — `"#VALUE!"`, `"#DIV/0!"` — not `None`. Two fixtures depend
on this, and the `IND_NUMERIC` rule exists to catch those error values on read.

`openpyxl` cannot write cached results at all, which is why
`write_without_cached_values` uses it: that fixture is exactly what a
script-generated, never-opened workbook looks like.

## Conventions

- Python ≥ 3.10, `from __future__ import annotations`, type hints on signatures.
- Runtime dependencies are `openpyxl` and `PyYAML`, pinned. Keep it that way:
  `xlsxwriter` and `pytest` are dev-only. Do not add pandas; the consolidation
  writes CSV through the standard library and does not need it.
- Records are frozen dataclasses in `model.py`. New output fields go there, and
  the CSV header follows automatically from the dataclass fields.
- Broad `except` is used in exactly three places, all deliberate and all
  commented: opening an arbitrary submitted file (`workbook.py`), isolating one
  file's processing from the batch (`cli.process_file`), and reading a metadata
  field during consolidation so a damaged sheet cannot stop it
  (`consolidate._safe_field`). Do not add a fourth without saying why.
- User-facing strings (findings, reports, README) are in English.
