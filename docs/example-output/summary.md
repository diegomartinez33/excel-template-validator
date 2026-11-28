# Batch validation summary

- Submissions processed: **12**
- Accepted: **4**
- Rejected: **7**
- Unreadable: **1**
- Values consolidated: **54**

## Per submission

| Submission | Status | Errors | Warnings | Values |
| --- | --- | --- | --- | --- |
| bad_metadata_XXX_2026.xlsx | rejected | 2 | 0 | 0 |
| cohort_growth_URY_2026.xlsx | accepted | 0 | 1 | 15 |
| corrupt_VEN_2026.xlsx | unreadable | 1 | 0 | 0 |
| formula_offbyone_CHL_2026.xlsx | rejected | 3 | 0 | 0 |
| implausible_ratio_ECU_2026.xlsx | accepted | 0 | 1 | 15 |
| missing_row_PRY_2026.xlsx | rejected | 3 | 0 | 0 |
| missing_sheet_BRA_2026.xlsx | rejected | 1 | 0 | 0 |
| negative_enrolment_ARG_2026.xlsx | rejected | 1 | 1 | 0 |
| not_recalculated_MEX_2026.xlsx | accepted | 0 | 1 | 9 |
| text_in_numeric_BOL_2026.xlsx | rejected | 3 | 0 | 0 |
| total_mismatch_PER_2026.xlsx | rejected | 1 | 1 | 0 |
| valid_COL_2026.xlsx | accepted | 0 | 0 | 15 |

## Findings by rule

Rules are ordered by how often they fired. Across a real collection cycle this
ordering is the most useful output of the run: a rule that fires for most
countries is usually a rule, a template or an instruction that needs changing,
not two hundred countries making the same mistake independently.

| Rule | Times fired | Submissions affected |
| --- | --- | --- |
| STRUCT_ROW_MISSING | 3 | 1 |
| IND_NUMERIC | 2 | 2 |
| REC_PUPIL_TEACHER_RATIO | 2 | 1 |
| PTR_PLAUSIBLE | 2 | 2 |
| ENR_NUMERIC | 2 | 1 |
| META_REQUIRED | 1 | 1 |
| META_COUNTRY_CODE | 1 | 1 |
| COHORT_PROGRESSION | 1 | 1 |
| FILE_UNREADABLE | 1 | 1 |
| STRUCT_SHEET_MISSING | 1 | 1 |
| ENR_NON_NEGATIVE | 1 | 1 |
| STRUCT_NOT_RECALCULATED | 1 | 1 |
| ENR_TOTAL_CONSISTENCY | 1 | 1 |
| REC_FORMULA_REPLACED | 1 | 1 |

