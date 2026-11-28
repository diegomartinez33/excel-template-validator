"""Loading and checking the declarative configuration.

The configuration is the part of this system most likely to be edited by someone
who is not its author, so it is checked on load and the errors name the offending
rule. A misconfigured rule that silently does nothing is worse than no rule at
all: the run reports a clean submission and nobody learns otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

CHECK_TYPES = {"required", "numeric", "range", "codelist", "sum_equals", "cohort_progression"}
RECONCILIATION_METHODS = {"sum", "ratio"}
SEVERITIES = {"error", "warning", "info"}


class ConfigError(Exception):
    """Raised when the spec or the rule set is not usable as written."""


@dataclass(frozen=True)
class SheetSpec:
    name: str
    kind: str  # "fields" | "table"
    cells: dict[str, str] | None = None  # field name -> cell, for kind="fields"
    first_data_row: int | None = None
    last_data_row: int | None = None
    key_column: str | None = None
    columns: dict[str, str] | None = None  # variable name -> column letter

    def cell_for(self, variable: str, row: int) -> str:
        """Return the A1 address of a table cell."""
        if self.columns is None or variable not in self.columns:
            raise ConfigError(f"sheet {self.name!r} has no column for variable {variable!r}")
        return f"{self.columns[variable]}{row}"

    @property
    def data_rows(self) -> range:
        if self.first_data_row is None or self.last_data_row is None:
            raise ConfigError(f"sheet {self.name!r} is not a table")
        return range(self.first_data_row, self.last_data_row + 1)


@dataclass(frozen=True)
class TemplateSpec:
    template_version: str
    sheets: dict[str, SheetSpec]
    expected_keys: list[str]

    def sheet(self, name: str) -> SheetSpec:
        if name not in self.sheets:
            raise ConfigError(f"rule refers to sheet {name!r}, which the template spec does not define")
        return self.sheets[name]


@dataclass(frozen=True)
class Rule:
    id: str
    description: str
    severity: str
    check: str
    sheet: str
    fields: list[str] | None = None
    columns: list[str] | None = None
    params: dict[str, Any] | None = None

    def param(self, name: str, default: Any = None) -> Any:
        return (self.params or {}).get(name, default)


@dataclass(frozen=True)
class ReconciliationRule:
    id: str
    description: str
    severity: str
    method: str
    output: dict[str, str]
    inputs: list[dict[str, str]]
    params: dict[str, Any] | None = None

    def param(self, name: str, default: Any = None) -> Any:
        return (self.params or {}).get(name, default)


@dataclass(frozen=True)
class Config:
    spec: TemplateSpec
    rules: list[Rule]
    reconciliation: list[ReconciliationRule]


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"configuration file not found: {path}")
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ConfigError(f"{path} does not contain a YAML mapping")
    return data


def load_spec(path: Path) -> TemplateSpec:
    raw = _load_yaml(path)
    for key in ("template_version", "sheets", "expected_keys"):
        if key not in raw:
            raise ConfigError(f"{path}: missing required key {key!r}")

    sheets: dict[str, SheetSpec] = {}
    for name, body in raw["sheets"].items():
        kind = body.get("kind")
        if kind == "fields":
            if not body.get("cells"):
                raise ConfigError(f"{path}: sheet {name!r} is kind 'fields' but declares no cells")
            sheets[name] = SheetSpec(name=name, kind="fields", cells=dict(body["cells"]))
        elif kind == "table":
            missing = [k for k in ("first_data_row", "last_data_row", "key_column", "columns") if k not in body]
            if missing:
                raise ConfigError(f"{path}: sheet {name!r} is kind 'table' but is missing {missing}")
            sheets[name] = SheetSpec(
                name=name,
                kind="table",
                first_data_row=int(body["first_data_row"]),
                last_data_row=int(body["last_data_row"]),
                key_column=str(body["key_column"]),
                columns=dict(body["columns"]),
            )
        else:
            raise ConfigError(f"{path}: sheet {name!r} has unknown kind {kind!r}; expected 'fields' or 'table'")

    return TemplateSpec(
        template_version=str(raw["template_version"]),
        sheets=sheets,
        expected_keys=[str(k) for k in raw["expected_keys"]],
    )


def load_rules(path: Path, spec: TemplateSpec) -> tuple[list[Rule], list[ReconciliationRule]]:
    raw = _load_yaml(path)

    rules: list[Rule] = []
    seen: set[str] = set()
    for body in raw.get("rules", []) or []:
        rule = Rule(
            id=str(body.get("id", "")),
            description=str(body.get("description", "")).strip(),
            severity=str(body.get("severity", "")),
            check=str(body.get("check", "")),
            sheet=str(body.get("sheet", "")),
            fields=[str(f) for f in body["fields"]] if body.get("fields") else None,
            columns=[str(c) for c in body["columns"]] if body.get("columns") else None,
            params=body.get("params"),
        )
        _check_rule(rule, spec, path)
        if rule.id in seen:
            raise ConfigError(f"{path}: duplicate rule id {rule.id!r}")
        seen.add(rule.id)
        rules.append(rule)

    recs: list[ReconciliationRule] = []
    for body in raw.get("reconciliation", []) or []:
        rec = ReconciliationRule(
            id=str(body.get("id", "")),
            description=str(body.get("description", "")).strip(),
            severity=str(body.get("severity", "")),
            method=str(body.get("method", "")),
            output=dict(body.get("output") or {}),
            inputs=[dict(i) for i in (body.get("inputs") or [])],
            params=body.get("params"),
        )
        _check_reconciliation(rec, spec, path)
        if rec.id in seen:
            raise ConfigError(f"{path}: duplicate rule id {rec.id!r}")
        seen.add(rec.id)
        recs.append(rec)

    if not rules and not recs:
        raise ConfigError(f"{path}: no rules declared")
    return rules, recs


def _check_rule(rule: Rule, spec: TemplateSpec, path: Path) -> None:
    where = f"{path}: rule {rule.id!r}"
    if not rule.id:
        raise ConfigError(f"{path}: a rule is missing its id")
    if rule.severity not in SEVERITIES:
        raise ConfigError(f"{where}: severity {rule.severity!r} is not one of {sorted(SEVERITIES)}")
    if rule.check not in CHECK_TYPES:
        raise ConfigError(f"{where}: check {rule.check!r} is not implemented; known checks are {sorted(CHECK_TYPES)}")
    sheet = spec.sheet(rule.sheet)

    if sheet.kind == "fields":
        if not rule.fields and rule.check != "cohort_progression":
            raise ConfigError(f"{where}: sheet {rule.sheet!r} holds fields, so the rule must list 'fields'")
        for fname in rule.fields or []:
            if fname not in (sheet.cells or {}):
                raise ConfigError(f"{where}: field {fname!r} is not declared for sheet {rule.sheet!r}")
    else:
        declared = set(sheet.columns or {})
        for cname in rule.columns or []:
            if cname not in declared:
                raise ConfigError(f"{where}: column {cname!r} is not declared for sheet {rule.sheet!r}")

    if rule.check == "range" and rule.param("min") is None and rule.param("max") is None:
        raise ConfigError(f"{where}: a 'range' check needs at least one of params.min or params.max")
    if rule.check == "codelist" and not rule.param("allowed"):
        raise ConfigError(f"{where}: a 'codelist' check needs params.allowed")
    if rule.check == "sum_equals":
        total, parts = rule.param("total"), rule.param("parts")
        if not total or not parts:
            raise ConfigError(f"{where}: a 'sum_equals' check needs params.total and params.parts")
        declared = set(sheet.columns or {})
        for cname in [total, *parts]:
            if cname not in declared:
                raise ConfigError(f"{where}: column {cname!r} is not declared for sheet {rule.sheet!r}")
    if rule.check == "cohort_progression":
        if not rule.param("column") or not rule.param("order"):
            raise ConfigError(f"{where}: a 'cohort_progression' check needs params.column and params.order")


def _check_reconciliation(rec: ReconciliationRule, spec: TemplateSpec, path: Path) -> None:
    where = f"{path}: reconciliation rule {rec.id!r}"
    if not rec.id:
        raise ConfigError(f"{path}: a reconciliation rule is missing its id")
    if rec.severity not in SEVERITIES:
        raise ConfigError(f"{where}: severity {rec.severity!r} is not one of {sorted(SEVERITIES)}")
    if rec.method not in RECONCILIATION_METHODS:
        raise ConfigError(
            f"{where}: method {rec.method!r} is not implemented; known methods are {sorted(RECONCILIATION_METHODS)}"
        )
    for ref in [rec.output, *rec.inputs]:
        sheet_name, column = ref.get("sheet"), ref.get("column")
        if not sheet_name or not column:
            raise ConfigError(f"{where}: every output/input needs both 'sheet' and 'column'")
        sheet = spec.sheet(sheet_name)
        if column not in (sheet.columns or {}):
            raise ConfigError(f"{where}: column {column!r} is not declared for sheet {sheet_name!r}")
    if rec.method == "ratio" and len(rec.inputs) != 2:
        raise ConfigError(f"{where}: a 'ratio' reconciliation needs exactly two inputs (numerator, denominator)")
    if rec.method == "sum" and len(rec.inputs) < 2:
        raise ConfigError(f"{where}: a 'sum' reconciliation needs at least two inputs")


def load_config(config_dir: Path) -> Config:
    """Load and check the whole configuration from a directory."""
    config_dir = Path(config_dir)
    spec = load_spec(config_dir / "template_spec.yaml")
    rules, recs = load_rules(config_dir / "rules.yaml", spec)
    return Config(spec=spec, rules=rules, reconciliation=recs)
