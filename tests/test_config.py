"""The configuration is checked on load, and these tests prove the checks bite.

A misconfigured rule that silently does nothing is the worst outcome available:
the run reports a clean submission and nobody finds out that a check stopped
running. Every test here asserts that a particular way of getting the YAML wrong
is refused loudly, with the offending rule named.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tvalidate.config import ConfigError, load_config, load_rules, load_spec

REPO = Path(__file__).resolve().parents[1]


def _write(tmp_path: Path, spec: dict, rules: dict) -> Path:
    (tmp_path / "template_spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    (tmp_path / "rules.yaml").write_text(yaml.safe_dump(rules), encoding="utf-8")
    return tmp_path


@pytest.fixture
def base_spec() -> dict:
    return {
        "template_version": "test",
        "expected_keys": ["ISCED 1"],
        "sheets": {
            "METADATA": {"kind": "fields", "cells": {"country_code": "B2"}},
            "ENROLMENT": {
                "kind": "table",
                "first_data_row": 3,
                "last_data_row": 3,
                "key_column": "A",
                "columns": {"male": "B", "female": "C", "total": "D"},
            },
        },
    }


def test_the_shipped_configuration_loads(config):
    assert config.spec.template_version
    assert config.rules
    assert config.reconciliation


def test_unknown_check_type_is_refused(tmp_path, base_spec):
    rules = {"rules": [{"id": "R1", "description": "x", "severity": "error", "check": "telepathy", "sheet": "ENROLMENT", "columns": ["male"]}]}
    with pytest.raises(ConfigError, match="telepathy"):
        load_config(_write(tmp_path, base_spec, rules))


def test_unknown_severity_is_refused(tmp_path, base_spec):
    rules = {"rules": [{"id": "R1", "description": "x", "severity": "maybe", "check": "numeric", "sheet": "ENROLMENT", "columns": ["male"]}]}
    with pytest.raises(ConfigError, match="severity"):
        load_config(_write(tmp_path, base_spec, rules))


def test_rule_against_an_undeclared_sheet_is_refused(tmp_path, base_spec):
    rules = {"rules": [{"id": "R1", "description": "x", "severity": "error", "check": "numeric", "sheet": "GHOST", "columns": ["male"]}]}
    with pytest.raises(ConfigError, match="GHOST"):
        load_config(_write(tmp_path, base_spec, rules))


def test_rule_against_an_undeclared_column_is_refused(tmp_path, base_spec):
    """The failure this prevents: a rule naming a column that was renamed.

    Without the check, the rule resolves to no cells, fires never, and the run
    looks clean.
    """
    rules = {"rules": [{"id": "R1", "description": "x", "severity": "error", "check": "numeric", "sheet": "ENROLMENT", "columns": ["mail"]}]}
    with pytest.raises(ConfigError, match="mail"):
        load_config(_write(tmp_path, base_spec, rules))


def test_range_without_bounds_is_refused(tmp_path, base_spec):
    rules = {"rules": [{"id": "R1", "description": "x", "severity": "error", "check": "range", "sheet": "ENROLMENT", "columns": ["male"]}]}
    with pytest.raises(ConfigError, match="params.min or params.max"):
        load_config(_write(tmp_path, base_spec, rules))


def test_codelist_without_allowed_values_is_refused(tmp_path, base_spec):
    rules = {"rules": [{"id": "R1", "description": "x", "severity": "error", "check": "codelist", "sheet": "METADATA", "fields": ["country_code"]}]}
    with pytest.raises(ConfigError, match="params.allowed"):
        load_config(_write(tmp_path, base_spec, rules))


def test_duplicate_rule_ids_are_refused(tmp_path, base_spec):
    rule = {"id": "R1", "description": "x", "severity": "error", "check": "numeric", "sheet": "ENROLMENT", "columns": ["male"]}
    with pytest.raises(ConfigError, match="duplicate"):
        load_config(_write(tmp_path, base_spec, {"rules": [rule, dict(rule)]}))


def test_ratio_reconciliation_needs_two_inputs(tmp_path, base_spec):
    rules = {
        "reconciliation": [
            {
                "id": "REC1",
                "description": "x",
                "severity": "error",
                "method": "ratio",
                "output": {"sheet": "ENROLMENT", "column": "total"},
                "inputs": [{"sheet": "ENROLMENT", "column": "male"}],
            }
        ]
    }
    with pytest.raises(ConfigError, match="exactly two inputs"):
        load_config(_write(tmp_path, base_spec, rules))


def test_empty_rule_set_is_refused(tmp_path, base_spec):
    with pytest.raises(ConfigError, match="no rules declared"):
        load_config(_write(tmp_path, base_spec, {"rules": []}))


def test_table_sheet_missing_its_geometry_is_refused(tmp_path):
    spec = {
        "template_version": "test",
        "expected_keys": ["ISCED 1"],
        "sheets": {"ENROLMENT": {"kind": "table", "columns": {"male": "B"}}},
    }
    (tmp_path / "template_spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    with pytest.raises(ConfigError, match="missing"):
        load_spec(tmp_path / "template_spec.yaml")


def test_every_shipped_rule_has_a_description(config):
    """A rule without a description cannot be reported usefully to a country."""
    for rule in [*config.rules, *config.reconciliation]:
        assert rule.description, rule.id
        assert rule.id.isupper() or "_" in rule.id
