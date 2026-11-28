"""Command-line entry point: one documented command runs a full cycle.

    python -m tvalidate --input fixtures --out out

Two operational properties are deliberate and worth stating, because they are the
difference between a script and something that can be run against two hundred
submissions on a deadline:

**Per-file isolation.** Every submission is processed inside its own try/except.
One corrupt, mislabelled or truncated file produces a finding and the batch
continues. A pipeline that stops on the first bad file means the person running it
discovers problems one per run, and in a collection window that is the difference
between an afternoon and a week.

**Idempotence.** The run writes deterministic output paths and overwrites them.
A corrected resubmission can be reprocessed without rebuilding the whole
database, and running the same batch twice produces the same result.
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import fields as dataclass_fields
from pathlib import Path

from .config import ConfigError, load_config
from .consolidate import consolidate
from .model import Finding, FileResult, Observation
from .report import batch_summary, file_report, write_text
from .validate import validate
from .workbook import WorkbookUnreadable, open_submission


def process_file(path: Path, config) -> FileResult:
    """Validate and consolidate one submission. Never raises."""
    result = FileResult(source_file=path.name)
    try:
        submission, structural = open_submission(path, config.spec)
    except WorkbookUnreadable as exc:
        result.readable = False
        result.findings.append(
            Finding(
                source_file=path.name,
                rule_id="FILE_UNREADABLE",
                severity="error",
                message=str(exc),
            )
        )
        return result

    result.findings.extend(structural)

    # If the workbook is missing required sheets there is nothing to validate
    # against; the structural findings already say so.
    if any(f.rule_id == "STRUCT_SHEET_MISSING" for f in structural):
        return result

    try:
        result.findings.extend(validate(submission, config))
    except Exception as exc:  # noqa: BLE001 - isolate this file, keep the batch alive
        result.findings.append(
            Finding(
                source_file=path.name,
                rule_id="VALIDATION_FAILED",
                severity="error",
                message=f"validation could not be completed: {type(exc).__name__}: {exc}",
            )
        )
        return result

    # Acceptance policy, stated in one place: errors block consolidation,
    # warnings travel with the data.
    result.accepted = not result.errors
    if result.accepted:
        result.observations.extend(consolidate(submission, config, result.findings))
    return result


def _write_csv(path: Path, rows: list, record_type) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [f.name for f in dataclass_fields(record_type)]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=header)
        writer.writeheader()
        for row in rows:
            writer.writerow(row.as_row())


def run(input_dir: Path, config_dir: Path, out_dir: Path) -> int:
    config = load_config(config_dir)

    paths = sorted(p for p in Path(input_dir).iterdir() if p.suffix.lower() in {".xlsx", ".xlsm"})
    if not paths:
        print(f"No workbooks found in {input_dir}", file=sys.stderr)
        return 2

    descriptions = {r.id: r.description for r in config.rules}
    descriptions.update({r.id: r.description for r in config.reconciliation})

    results = [process_file(p, config) for p in paths]

    out_dir = Path(out_dir)
    _write_csv(out_dir / "findings.csv", [f for r in results for f in r.findings], Finding)
    _write_csv(out_dir / "consolidated.csv", [o for r in results for o in r.observations], Observation)
    for r in results:
        write_text(out_dir / "reports" / f"{Path(r.source_file).stem}.md", file_report(r, descriptions))
    write_text(out_dir / "summary.md", batch_summary(results))

    accepted = sum(1 for r in results if r.accepted)
    print(
        f"{len(results)} submission(s) processed: {accepted} accepted, "
        f"{len(results) - accepted} requiring correction. "
        f"Output written to {out_dir}/"
    )
    return 0 if accepted == len(results) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tvalidate",
        description="Validate and consolidate a batch of Excel template submissions.",
    )
    repo_root = Path(__file__).resolve().parents[2]
    parser.add_argument("--input", type=Path, default=repo_root / "fixtures", help="directory of submissions")
    parser.add_argument("--config", type=Path, default=repo_root / "config", help="directory holding the YAML config")
    parser.add_argument("--out", type=Path, default=repo_root / "out", help="output directory")
    args = parser.parse_args(argv)

    try:
        return run(args.input, args.config, args.out)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
