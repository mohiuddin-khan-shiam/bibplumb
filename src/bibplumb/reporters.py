"""Output formatters: Terminal, JSON, Markdown, SARIF 2.1.0, and BibTeX diff."""

from __future__ import annotations

import json
from typing import Any

from bibplumb.models import (
    AuditReport,
    DiffResult,
    Severity,
    VerificationReport,
)
from bibplumb.rules import RULES

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
TOOL_NAME = "bibplumb"
TOOL_VERSION = "0.1.0"
TOOL_INFO_URI = "https://github.com/mohiuddin-khan-shiam/bibplumb"


def _sarif_level(severity: Severity) -> str:
    if severity == Severity.ERROR:
        return "error"
    if severity == Severity.WARNING:
        return "warning"
    return "note"


def format_audit_terminal(report: AuditReport) -> str:
    """Render an :class:`AuditReport` as a readable terminal table."""
    lines: list[str] = [f"bibplumb audit: {report.file} ({report.entry_count} entries)"]
    if not report.findings:
        lines.append("PASS: No issues found.")
        return "\n".join(lines)

    lines.append("-" * 78)
    lines.append(f"{'LOC':<10} {'SEV':<7} {'RULE':<6} {'KEY':<22} MESSAGE")
    lines.append("-" * 78)
    for f in report.findings:
        loc = f"L{f.line}:{f.column}"
        key = (f.key or "-")[:21]
        lines.append(f"{loc:<10} {f.severity.value.upper():<7} {f.rule:<6} {key:<22} {f.message}")
    lines.append("-" * 78)
    lines.append(
        f"Summary: {report.error_count} error(s), {report.warning_count} warning(s), "
        f"{report.info_count} info ({len(report.findings)} total)"
    )
    return "\n".join(lines)


def format_audit_json(report: AuditReport) -> str:
    """Render an :class:`AuditReport` as pretty-printed JSON."""
    return json.dumps(report.to_dict(), indent=2) + "\n"


def format_audit_markdown(report: AuditReport) -> str:
    """Render an :class:`AuditReport` as GitHub-flavored Markdown."""
    lines: list[str] = [
        f"## bibplumb Audit: `{report.file}`",
        "",
        f"- **Entries checked:** {report.entry_count}",
        f"- **Errors:** {report.error_count}",
        f"- **Warnings:** {report.warning_count}",
        f"- **Info:** {report.info_count}",
        "",
    ]
    if report.manuscripts:
        joined = ", ".join(f"`{m}`" for m in report.manuscripts)
        lines.append(f"- **Manuscripts:** {joined}")
        lines.append("")

    if not report.findings:
        lines.append("All checks passed with zero findings.")
        return "\n".join(lines) + "\n"

    lines.append("| Line | Severity | Rule | Key | Message |")
    lines.append("| ---: | :--- | :--- | :--- | :--- |")
    for f in report.findings:
        key = f"`{f.key}`" if f.key else "-"
        msg = f.message.replace("|", "\\|")
        lines.append(f"| {f.line} | {f.severity.value} | `{f.rule}` | {key} | {msg} |")
    return "\n".join(lines) + "\n"


def format_audit_sarif(report: AuditReport) -> str:
    """Render an :class:`AuditReport` as valid SARIF 2.1.0 JSON."""
    rules_payload: list[dict[str, Any]] = [
        {
            "id": r.code,
            "name": r.name,
            "shortDescription": {"text": r.description},
            "help": {"text": r.fix_hint or r.description},
            "defaultConfiguration": {"level": _sarif_level(r.default_severity)},
        }
        for r in RULES
    ]

    results_payload: list[dict[str, Any]] = []
    for f in report.findings:
        results_payload.append(
            {
                "ruleId": f.rule,
                "level": _sarif_level(f.severity),
                "message": {"text": f.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": f.file.replace("\\", "/")},
                            "region": {
                                "startLine": max(1, f.line),
                                "startColumn": max(1, f.column),
                            },
                        }
                    }
                ],
            }
        )

    sarif: dict[str, Any] = {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": TOOL_NAME,
                        "version": TOOL_VERSION,
                        "informationUri": TOOL_INFO_URI,
                        "rules": rules_payload,
                    }
                },
                "results": results_payload,
            }
        ],
    }
    return json.dumps(sarif, indent=2) + "\n"


def format_audit(report: AuditReport, fmt: str) -> str:
    """Dispatch audit report rendering by format name."""
    if fmt == "terminal":
        return format_audit_terminal(report) + "\n"
    if fmt == "json":
        return format_audit_json(report)
    if fmt == "markdown":
        return format_audit_markdown(report)
    if fmt == "sarif":
        return format_audit_sarif(report)
    raise ValueError(f"Unsupported audit format: {fmt!r}")


def format_verification_terminal(report: VerificationReport) -> str:
    """Render a :class:`VerificationReport` for terminal display."""
    counts = report.counts()
    lines: list[str] = [f"bibplumb verify: {report.file} ({len(report.results)} entries)"]
    lines.append("-" * 82)
    lines.append(f"{'KEY':<24} {'STATUS':<11} {'SOURCE':<9} {'SIM':<6} {'YR':<4} {'AU':<4} NOTES")
    lines.append("-" * 82)
    for r in report.results:
        sim = f"{r.title_similarity:.0%}" if r.title_similarity is not None else "-"
        yr = "ok" if r.year_match is True else ("no" if r.year_match is False else "-")
        au = (
            "ok"
            if r.first_author_match is True
            else ("no" if r.first_author_match is False else "-")
        )
        src = (r.source or "-") + ("*" if r.cached else "")
        note = "; ".join(r.notes)
        lines.append(
            f"{r.key[:23]:<24} {r.status.value.upper():<11} {src:<9} {sim:<6} {yr:<4} {au:<4} {note}"
        )
    lines.append("-" * 82)
    lines.append(
        "Summary: "
        f"{counts['verified']} verified, {counts['mismatch']} mismatch, "
        f"{counts['retracted']} retracted, {counts['not_found']} not_found, "
        f"{counts['unverified']} unverified"
    )
    return "\n".join(lines) + "\n"


def format_verification_json(report: VerificationReport) -> str:
    return json.dumps(report.to_dict(), indent=2) + "\n"


def format_verification_markdown(report: VerificationReport) -> str:
    counts = report.counts()
    lines: list[str] = [
        f"## bibplumb Verification: `{report.file}`",
        "",
        f"- **Verified:** {counts['verified']}",
        f"- **Mismatch:** {counts['mismatch']}",
        f"- **Retracted:** {counts['retracted']}",
        f"- **Not found:** {counts['not_found']}",
        f"- **Unverified:** {counts['unverified']}",
        "",
        "| Key | Status | Source | Title Sim | Year | Author | Notes |",
        "| :--- | :--- | :--- | ---: | :--- | :--- | :--- |",
    ]
    for r in report.results:
        sim = f"{r.title_similarity:.0%}" if r.title_similarity is not None else "-"
        yr = "match" if r.year_match is True else ("mismatch" if r.year_match is False else "-")
        au = (
            "match"
            if r.first_author_match is True
            else ("mismatch" if r.first_author_match is False else "-")
        )
        note = "; ".join(r.notes).replace("|", "\\|")
        lines.append(
            f"| `{r.key}` | {r.status.value} | {r.source or '-'} | {sim} | {yr} | {au} | {note} |"
        )
    return "\n".join(lines) + "\n"


def format_verification(report: VerificationReport, fmt: str) -> str:
    if fmt == "terminal":
        return format_verification_terminal(report)
    if fmt == "json":
        return format_verification_json(report)
    if fmt == "markdown":
        return format_verification_markdown(report)
    if fmt == "sarif":
        # Convert verification issues to SARIF via AuditReport semantics.
        from bibplumb.models import Finding

        findings: list[Finding] = []
        for r in report.results:
            if r.status.value == "verified":
                continue
            sev = (
                Severity.ERROR if r.status.value in {"retracted", "mismatch"} else Severity.WARNING
            )
            msg = "; ".join(r.notes) or f"Verification status: {r.status.value}"
            findings.append(
                Finding(
                    rule=f"BV-{r.status.value.upper()}",
                    severity=sev,
                    message=msg,
                    file=report.file,
                    line=r.line,
                    key=r.key,
                )
            )
        audit_equiv = AuditReport(
            file=report.file, entry_count=len(report.results), findings=findings
        )
        return format_audit_sarif(audit_equiv)
    raise ValueError(f"Unsupported verification format: {fmt!r}")


def format_diff_terminal(diff: DiffResult) -> str:
    lines: list[str] = [
        f"bibplumb diff: {diff.old_file} -> {diff.new_file}",
        f"Added: {len(diff.added)}, Removed: {len(diff.removed)}, "
        f"Modified: {len(diff.modified)}, Unchanged: {diff.unchanged_count}",
    ]
    for k in diff.added:
        lines.append(f"+ {k}")
    for k in diff.removed:
        lines.append(f"- {k}")
    for m in diff.modified:
        type_note = f" ({m.old_type} -> {m.new_type})" if m.old_type != m.new_type else ""
        lines.append(f"~ {m.key}{type_note}")
        for ch in m.changes:
            lines.append(f"    {ch.field_name}: {ch.old_value!r} -> {ch.new_value!r}")
    return "\n".join(lines) + "\n"


def format_diff_json(diff: DiffResult) -> str:
    return json.dumps(diff.to_dict(), indent=2) + "\n"


def format_diff_markdown(diff: DiffResult) -> str:
    lines: list[str] = [
        f"## bibplumb Diff: `{diff.old_file}` -> `{diff.new_file}`",
        "",
        f"- **Added:** {len(diff.added)}",
        f"- **Removed:** {len(diff.removed)}",
        f"- **Modified:** {len(diff.modified)}",
        f"- **Unchanged:** {diff.unchanged_count}",
    ]
    if diff.added:
        lines.extend(["", "### Added", *[f"- `{k}`" for k in diff.added]])
    if diff.removed:
        lines.extend(["", "### Removed", *[f"- `{k}`" for k in diff.removed]])
    if diff.modified:
        lines.extend(["", "### Modified"])
        for m in diff.modified:
            lines.append(f"- **`{m.key}`** (`{m.old_type}` -> `{m.new_type}`)")
            for ch in m.changes:
                lines.append(f"  - `{ch.field_name}`: `{ch.old_value}` -> `{ch.new_value}`")
    return "\n".join(lines) + "\n"


def format_diff(diff: DiffResult, fmt: str) -> str:
    if fmt == "terminal":
        return format_diff_terminal(diff)
    if fmt == "json":
        return format_diff_json(diff)
    if fmt == "markdown":
        return format_diff_markdown(diff)
    raise ValueError(f"Unsupported diff format: {fmt!r}")
