# Validation report: formula_offbyone_CHL_2026.xlsx

**Status: rejected.** 3 error(s), 0 warning(s), 0 value(s) consolidated.

## Errors

These must be corrected before the submission can be accepted.

| Cell | Row | Variable | Rule | Reported | Expected | Detail |
| --- | --- | --- | --- | --- | --- | --- |
| `INDICATORS!B5` | ISCED 3 | pupil_teacher_ratio | IND_NUMERIC | #DIV/0! | a number | pupil_teacher_ratio must be a number but holds '#DIV/0!' |
| `INDICATORS!B3` | ISCED 1 | pupil_teacher_ratio | REC_PUPIL_TEACHER_RATIO | 32.0794 | 27.9917 | the template reports pupil_teacher_ratio as 32.0794 but recomputing it from the raw entries gives 27.9917. The formula in the workbook is '=ENROLMENT!D3/TEACHERS!B4'. Either the formula or the methodology is wrong. |
| `INDICATORS!B4` | ISCED 2 | pupil_teacher_ratio | REC_PUPIL_TEACHER_RATIO | 34.6935 | 27.3143 | the template reports pupil_teacher_ratio as 34.6935 but recomputing it from the raw entries gives 27.3143. The formula in the workbook is '=ENROLMENT!D4/TEACHERS!B5'. Either the formula or the methodology is wrong. |

## Rules that fired

- **IND_NUMERIC** — Derived indicators must be numeric. A non-numeric value here is normally a spreadsheet error value such as #DIV/0! or #VALUE!, which means the template formula failed to evaluate for this row.
- **REC_PUPIL_TEACHER_RATIO** — Recompute the pupil-teacher ratio as total enrolment over teachers.

