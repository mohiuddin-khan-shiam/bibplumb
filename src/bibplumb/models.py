"""Data models for bibplumb."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    """Diagnostic severity level."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class VerificationStatus(str, Enum):
    """Outcome of verifying a bibliography entry against external APIs."""

    VERIFIED = "verified"
    MISMATCH = "mismatch"
    RETRACTED = "retracted"
    NOT_FOUND = "not_found"
    UNVERIFIED = "unverified"


@dataclass(frozen=True)
class RuleInfo:
    """Metadata describing an audit rule."""

    code: str
    name: str
    default_severity: Severity
    description: str
    fix_hint: str = ""


@dataclass(frozen=True)
class ParseIssue:
    """Syntax or recovery issue produced by the BibTeX parser."""

    line: int
    column: int
    message: str
    severity: Severity = Severity.ERROR


@dataclass
class BibEntry:
    """Single parsed BibTeX/BibLaTeX entry."""

    entry_type: str
    key: str
    fields: dict[str, str]
    raw_fields: dict[str, str] = field(default_factory=dict)
    field_lines: dict[str, int] = field(default_factory=dict)
    field_is_bare: set[str] = field(default_factory=set)
    line: int = 1
    end_line: int = 1

    def get(self, name: str, default: str = "") -> str:
        """Return a resolved field value by case-insensitive name."""
        return self.fields.get(name.lower(), default)


@dataclass
class BibDocument:
    """Parsed representation of a ``.bib`` file."""

    entries: list[BibEntry] = field(default_factory=list)
    strings: dict[str, str] = field(default_factory=dict)
    preambles: list[str] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)
    source: str = "<string>"


@dataclass(frozen=True)
class Finding:
    """Single audit finding emitted by offline checks."""

    rule: str
    severity: Severity
    message: str
    file: str
    line: int = 1
    column: int = 1
    key: str | None = None
    field_name: str | None = None
    suggestion: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize finding to a JSON-compatible dictionary."""
        return {
            "rule": self.rule,
            "severity": self.severity.value,
            "message": self.message,
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "key": self.key,
            "field": self.field_name,
            "suggestion": self.suggestion,
        }


@dataclass
class AuditReport:
    """Aggregated offline audit report."""

    file: str
    entry_count: int
    findings: list[Finding] = field(default_factory=list)
    manuscripts: list[str] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.WARNING)

    @property
    def info_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.INFO)

    def to_dict(self) -> dict[str, Any]:
        """Serialize report to a JSON-compatible dictionary."""
        return {
            "file": self.file,
            "entry_count": self.entry_count,
            "manuscripts": list(self.manuscripts),
            "summary": {
                "total": len(self.findings),
                "errors": self.error_count,
                "warnings": self.warning_count,
                "info": self.info_count,
            },
            "findings": [f.to_dict() for f in self.findings],
        }


@dataclass(frozen=True)
class FieldChange:
    """Difference in a single field between two versions of an entry."""

    field_name: str
    old_value: str | None
    new_value: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field_name,
            "old": self.old_value,
            "new": self.new_value,
        }


@dataclass(frozen=True)
class EntryDiff:
    """Field-level differences for a modified citation key."""

    key: str
    old_type: str
    new_type: str
    changes: list[FieldChange] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "old_type": self.old_type,
            "new_type": self.new_type,
            "changes": [c.to_dict() for c in self.changes],
        }


@dataclass
class DiffResult:
    """Structural diff between two ``.bib`` files."""

    old_file: str
    new_file: str
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    modified: list[EntryDiff] = field(default_factory=list)
    unchanged_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "old_file": self.old_file,
            "new_file": self.new_file,
            "summary": {
                "added": len(self.added),
                "removed": len(self.removed),
                "modified": len(self.modified),
                "unchanged": self.unchanged_count,
            },
            "added": list(self.added),
            "removed": list(self.removed),
            "modified": [m.to_dict() for m in self.modified],
        }


@dataclass
class VerificationResult:
    """Live verification outcome for a single BibTeX entry."""

    key: str
    line: int
    status: VerificationStatus
    source: str | None = None
    identifier: str | None = None
    title_similarity: float | None = None
    year_match: bool | None = None
    first_author_match: bool | None = None
    retracted: bool = False
    matched_title: str | None = None
    matched_year: str | None = None
    matched_author: str | None = None
    notes: list[str] = field(default_factory=list)
    cached: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "line": self.line,
            "status": self.status.value,
            "source": self.source,
            "identifier": self.identifier,
            "title_similarity": (
                round(self.title_similarity, 4) if self.title_similarity is not None else None
            ),
            "year_match": self.year_match,
            "first_author_match": self.first_author_match,
            "retracted": self.retracted,
            "matched_title": self.matched_title,
            "matched_year": self.matched_year,
            "matched_author": self.matched_author,
            "notes": list(self.notes),
            "cached": self.cached,
        }


@dataclass
class VerificationReport:
    """Aggregated live verification report."""

    file: str
    results: list[VerificationResult] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        out = {status.value: 0 for status in VerificationStatus}
        for res in self.results:
            out[res.status.value] += 1
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "summary": {
                "total": len(self.results),
                **self.counts(),
            },
            "results": [r.to_dict() for r in self.results],
        }
