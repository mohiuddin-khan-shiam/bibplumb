"""bibplumb: Offline-first BibTeX/BibLaTeX auditor, formatter, and verifier."""

from __future__ import annotations

from bibplumb.checks import audit_document, diff_documents
from bibplumb.models import (
    AuditReport,
    BibDocument,
    BibEntry,
    DiffResult,
    Finding,
    ParseIssue,
    RuleInfo,
    Severity,
    VerificationReport,
    VerificationResult,
    VerificationStatus,
)
from bibplumb.parser import format_document, parse_bibtex, parse_file
from bibplumb.rules import RULES, get_rule

__version__ = "0.1.0"

__all__ = [
    "RULES",
    "AuditReport",
    "BibDocument",
    "BibEntry",
    "DiffResult",
    "Finding",
    "ParseIssue",
    "RuleInfo",
    "Severity",
    "VerificationReport",
    "VerificationResult",
    "VerificationStatus",
    "__version__",
    "audit_document",
    "diff_documents",
    "format_document",
    "get_rule",
    "parse_bibtex",
    "parse_file",
]
