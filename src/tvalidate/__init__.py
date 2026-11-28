"""Validation and consolidation of Excel-based data collection templates.

A worked demonstration of the pattern described in the README: declarative rules,
structural validation before value reading, independent reconciliation of derived
values against the workbook's own formula results, per-file isolation, and a
consolidated long-format output carrying provenance.
"""

from .config import Config, ConfigError, load_config
from .consolidate import consolidate
from .model import Finding, FileResult, Observation
from .validate import validate
from .workbook import WorkbookUnreadable, open_submission

__all__ = [
    "Config",
    "ConfigError",
    "Finding",
    "FileResult",
    "Observation",
    "WorkbookUnreadable",
    "consolidate",
    "load_config",
    "open_submission",
    "validate",
]

__version__ = "0.1.0"
