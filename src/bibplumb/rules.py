"""Rule registry for bibplumb offline audits."""

from __future__ import annotations

from bibplumb.models import RuleInfo, Severity

RULES: tuple[RuleInfo, ...] = (
    RuleInfo(
        code="BP000",
        name="parse-error",
        default_severity=Severity.ERROR,
        description="Malformed BibTeX/BibLaTeX syntax encountered during parsing.",
        fix_hint="Fix mismatched braces, missing commas, or invalid entry headers.",
    ),
    RuleInfo(
        code="BP001",
        name="duplicate-key",
        default_severity=Severity.ERROR,
        description="Duplicate citation keys detected (case-insensitive).",
        fix_hint="Rename or merge duplicate entries so every citation key is unique.",
    ),
    RuleInfo(
        code="BP002",
        name="missing-required-field",
        default_severity=Severity.ERROR,
        description="Entry is missing one or more required fields for its entry type.",
        fix_hint="Add the missing required BibTeX fields or change the entry type.",
    ),
    RuleInfo(
        code="BP003",
        name="invalid-identifier",
        default_severity=Severity.ERROR,
        description="Malformed DOI syntax or invalid arXiv identifier format.",
        fix_hint="Use bare DOI syntax (10.xxxx/...) or valid arXiv ID (YYMM.NNNNN or archive/YYMMNNN).",
    ),
    RuleInfo(
        code="BP004",
        name="duplicate-doi",
        default_severity=Severity.ERROR,
        description="Multiple distinct entries share the same normalized DOI.",
        fix_hint="Deduplicate the entries and update manuscript citations to one canonical key.",
    ),
    RuleInfo(
        code="BP005",
        name="fuzzy-duplicate",
        default_severity=Severity.WARNING,
        description="Two entries have highly similar titles and matching author/year signals.",
        fix_hint="Check whether the same work is cited under two keys and consolidate if so.",
    ),
    RuleInfo(
        code="BP006",
        name="invalid-year-or-pages",
        default_severity=Severity.WARNING,
        description="Suspicious or invalid year (non-numeric, out of range, future) or malformed page range.",
        fix_hint="Use a 4-digit publication year and en-dash page ranges (e.g. 770--778).",
    ),
    RuleInfo(
        code="BP007",
        name="title-or-placeholder-quality",
        default_severity=Severity.WARNING,
        description="Unprotected capitalization in titles, empty fields, or placeholder markers (TODO, TBD, FIXME, XXXX).",
        fix_hint="Wrap acronyms/proper nouns in braces (e.g. {BERT}), populate empty fields, and resolve placeholders.",
    ),
    RuleInfo(
        code="BP008",
        name="manuscript-xref",
        default_severity=Severity.ERROR,
        description="Cross-check mismatch between manuscript citations and bibliography entries (undefined or unused keys).",
        fix_hint="Add missing entries for undefined citations and prune or cite unused bibliography entries.",
    ),
)

_RULE_BY_CODE: dict[str, RuleInfo] = {rule.code: rule for rule in RULES}


def get_rule(code: str) -> RuleInfo | None:
    """Look up rule metadata by code (e.g. ``BP001``)."""
    return _RULE_BY_CODE.get(code.upper())
