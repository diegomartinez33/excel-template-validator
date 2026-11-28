# Example output

`out/` is generated and git-ignored, so these three files are copied here and
committed on purpose: they let someone reading the repository on the web see what
a run produces without cloning it.

- `summary.md` — the batch summary across all 12 fixture submissions.
- `formula_offbyone_CHL_2026.md` — the reconciliation case. Every number in that
  workbook is internally consistent and no ordinary validation rule fires; the
  broken formula is visible only because each indicator is recomputed
  independently and compared against the result the template's own formula
  produced.
- `valid_COL_2026.md` — what a clean submission looks like.

Regenerate them with `python -m tvalidate --input fixtures` (after
`pip install -e .` from the repository root, so the package is importable).
