"""Generated reports.

The per-file report and the batch summary are generated from the same findings
that drive the accept/reject decision. They are not assembled separately, so the
report and the decision cannot disagree with each other, and a quality-control
checklist is a by-product of the run rather than a document somebody fills in
afterwards.

The per-file report is written for the person who has to fix the submission, so
it leads with the cell address and says what was expected, not only what was
wrong.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .model import FileResult


def _fmt(value) -> str:
    if value is None:
        return "(empty)"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def file_report(result: FileResult, rule_descriptions: dict[str, str]) -> str:
    """A markdown validation report for one submission."""
    lines: list[str] = [f"# Validation report: {result.source_file}", ""]

    if not result.readable:
        lines += [
            "**Status: could not be read.**",
            "",
            "The file could not be opened as a workbook, so no validation was performed.",
            "",
        ]
        for f in result.findings:
            lines.append(f"- {f.message}")
        return "\n".join(lines) + "\n"

    status = "accepted" if result.accepted else "rejected"
    lines += [
        f"**Status: {status}.** "
        f"{len(result.errors)} error(s), {len(result.warnings)} warning(s), "
        f"{len(result.observations)} value(s) consolidated.",
        "",
    ]

    for severity, title, explanation in (
        ("error", "Errors", "These must be corrected before the submission can be accepted."),
        ("warning", "Warnings", "These values are possible but implausible and need review."),
    ):
        items = [f for f in result.findings if f.severity == severity]
        if not items:
            continue
        lines += [f"## {title}", "", explanation, ""]
        lines += ["| Cell | Row | Variable | Rule | Reported | Expected | Detail |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for f in items:
            lines.append(
                "| {cell} | {row} | {var} | {rule} | {obs} | {exp} | {msg} |".format(
                    cell=f"`{f.sheet}!{f.cell}`" if f.cell else (f.sheet or ""),
                    row=f.row_key or "",
                    var=f.variable or "",
                    rule=f.rule_id,
                    obs=_fmt(f.observed),
                    exp=_fmt(f.expected),
                    msg=f.message,
                )
            )
        lines.append("")

    fired = sorted({f.rule_id for f in result.findings})
    if fired:
        lines += ["## Rules that fired", ""]
        for rule_id in fired:
            description = rule_descriptions.get(rule_id, "")
            lines.append(f"- **{rule_id}** — {description}" if description else f"- **{rule_id}**")
        lines.append("")

    if not result.findings:
        lines += ["No findings. Every declared rule passed and every derived value reconciled.", ""]

    return "\n".join(lines) + "\n"


def batch_summary(results: list[FileResult]) -> str:
    """A markdown summary across the whole batch."""
    accepted = [r for r in results if r.accepted]
    rejected = [r for r in results if r.readable and not r.accepted]
    unreadable = [r for r in results if not r.readable]

    lines = [
        "# Batch validation summary",
        "",
        f"- Submissions processed: **{len(results)}**",
        f"- Accepted: **{len(accepted)}**",
        f"- Rejected: **{len(rejected)}**",
        f"- Unreadable: **{len(unreadable)}**",
        f"- Values consolidated: **{sum(len(r.observations) for r in results)}**",
        "",
        "## Per submission",
        "",
        "| Submission | Status | Errors | Warnings | Values |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in sorted(results, key=lambda r: r.source_file):
        status = "accepted" if r.accepted else ("unreadable" if not r.readable else "rejected")
        lines.append(
            f"| {r.source_file} | {status} | {len(r.errors)} | {len(r.warnings)} | {len(r.observations)} |"
        )
    lines.append("")

    counts = Counter(f.rule_id for r in results for f in r.findings)
    if counts:
        lines += [
            "## Findings by rule",
            "",
            "Rules are ordered by how often they fired. Across a real collection cycle this",
            "ordering is the most useful output of the run: a rule that fires for most",
            "countries is usually a rule, a template or an instruction that needs changing,",
            "not two hundred countries making the same mistake independently.",
            "",
            "| Rule | Times fired | Submissions affected |",
            "| --- | --- | --- |",
        ]
        per_file = {
            rule_id: len({r.source_file for r in results for f in r.findings if f.rule_id == rule_id})
            for rule_id in counts
        }
        for rule_id, n in counts.most_common():
            lines.append(f"| {rule_id} | {n} | {per_file[rule_id]} |")
        lines.append("")

    return "\n".join(lines) + "\n"


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
