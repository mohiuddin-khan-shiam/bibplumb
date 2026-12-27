"""Command-line interface for bibplumb."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from bibplumb import __version__
from bibplumb.checks import audit_document, diff_documents
from bibplumb.models import VerificationStatus
from bibplumb.parser import format_document, parse_file
from bibplumb.reporters import format_audit, format_diff, format_verification
from bibplumb.rules import RULES
from bibplumb.verifier import ScholarlyVerifier


def _write_output(rendered: str, out_path: str | None) -> None:
    if out_path is not None:
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(rendered, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(rendered)


def _cmd_check(args: argparse.Namespace) -> int:
    bib_path = Path(args.file)
    if not bib_path.exists():
        sys.stderr.write(f"bibplumb: error: file not found: {bib_path}\n")
        return 2

    manuscripts = list(args.manuscript or [])
    for ms in manuscripts:
        if not Path(ms).exists():
            sys.stderr.write(f"bibplumb: error: manuscript not found: {ms}\n")
            return 2

    doc = parse_file(bib_path)
    report = audit_document(doc, manuscripts=manuscripts)
    rendered = format_audit(report, args.format)
    _write_output(rendered, args.out)

    if args.fail_on == "warn":
        return 1 if (report.error_count > 0 or report.warning_count > 0) else 0
    return 1 if report.error_count > 0 else 0


def _cmd_verify(args: argparse.Namespace) -> int:
    bib_path = Path(args.file)
    if not bib_path.exists():
        sys.stderr.write(f"bibplumb: error: file not found: {bib_path}\n")
        return 2

    doc = parse_file(bib_path)
    verifier = ScholarlyVerifier(
        timeout=args.timeout,
        mailto=args.mailto,
        delay_seconds=args.delay,
        cache_path=args.cache,
    )
    report = verifier.verify_document(doc)
    rendered = format_verification(report, args.format)
    _write_output(rendered, args.out)

    has_issue = any(
        r.status
        in {VerificationStatus.RETRACTED, VerificationStatus.MISMATCH, VerificationStatus.NOT_FOUND}
        for r in report.results
    )
    return 1 if has_issue else 0


def _cmd_format(args: argparse.Namespace) -> int:
    bib_path = Path(args.file)
    if not bib_path.exists():
        sys.stderr.write(f"bibplumb: error: file not found: {bib_path}\n")
        return 2

    original = bib_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    doc = parse_file(bib_path)
    formatted = format_document(doc, sort_keys=bool(args.sort_keys))

    if args.check:
        if original != formatted:
            sys.stderr.write(f"bibplumb: {bib_path} is not canonically formatted.\n")
            return 1
        return 0

    if args.write:
        bib_path.write_text(formatted, encoding="utf-8", newline="\n")
        return 0

    sys.stdout.write(formatted)
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    old_path = Path(args.old_file)
    new_path = Path(args.new_file)
    for p in (old_path, new_path):
        if not p.exists():
            sys.stderr.write(f"bibplumb: error: file not found: {p}\n")
            return 2

    old_doc = parse_file(old_path)
    new_doc = parse_file(new_path)
    diff = diff_documents(old_doc, new_doc)
    rendered = format_diff(diff, args.format)
    _write_output(rendered, args.out)
    return 0


def _cmd_rules(_args: argparse.Namespace) -> int:
    lines: list[str] = [f"{'CODE':<6} {'SEV':<8} {'NAME':<28} DESCRIPTION", "-" * 88]
    for rule in RULES:
        lines.append(
            f"{rule.code:<6} {rule.default_severity.value:<8} {rule.name:<28} {rule.description}"
        )
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bibplumb",
        description=(
            "Offline-first BibTeX/BibLaTeX citation integrity auditor, "
            "canonical formatter, and live Crossref/OpenAlex/arXiv verifier."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"bibplumb {__version__}",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser(
        "check", help="Run offline structural and quality checks on a .bib file."
    )
    p_check.add_argument("file", help="Path to the .bib file to audit.")
    p_check.add_argument(
        "--manuscript",
        action="append",
        default=[],
        metavar="PATH",
        help="Path to a .tex or .md manuscript file for citation cross-checking (repeatable).",
    )
    p_check.add_argument(
        "--format",
        choices=("terminal", "json", "markdown", "sarif"),
        default="terminal",
        help="Output format (default: terminal).",
    )
    p_check.add_argument("--out", metavar="PATH", help="Write report to a file instead of stdout.")
    p_check.add_argument(
        "--fail-on",
        choices=("error", "warn"),
        default="error",
        help="Exit with status 1 on errors only (default) or on warnings as well.",
    )
    p_check.set_defaults(func=_cmd_check)

    p_verify = sub.add_parser(
        "verify",
        help="Verify entries live against Crossref, OpenAlex, and arXiv.",
    )
    p_verify.add_argument("file", help="Path to the .bib file to verify.")
    p_verify.add_argument("--cache", metavar="PATH", help="Optional JSON cache file path.")
    p_verify.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="HTTP request timeout in seconds (default: 10).",
    )
    p_verify.add_argument(
        "--delay",
        type=float,
        default=0.2,
        help="Delay in seconds between live HTTP requests (default: 0.2).",
    )
    p_verify.add_argument(
        "--mailto", metavar="EMAIL", help="Polite contact email for API User-Agent/params."
    )
    p_verify.add_argument(
        "--format",
        choices=("terminal", "json", "markdown", "sarif"),
        default="terminal",
        help="Output format (default: terminal).",
    )
    p_verify.add_argument("--out", metavar="PATH", help="Write report to a file instead of stdout.")
    p_verify.set_defaults(func=_cmd_verify)

    p_format = sub.add_parser("format", help="Canonically format a .bib file.")
    p_format.add_argument("file", help="Path to the .bib file to format.")
    p_format.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if the file is not already canonically formatted.",
    )
    p_format.add_argument(
        "--write",
        action="store_true",
        help="Rewrite the file in place.",
    )
    p_format.add_argument(
        "--sort-keys",
        action="store_true",
        help="Sort entries alphabetically by citation key (case-insensitive).",
    )
    p_format.set_defaults(func=_cmd_format)

    p_diff = sub.add_parser("diff", help="Show structural field-level diff between two .bib files.")
    p_diff.add_argument("old_file", help="Path to the older .bib file.")
    p_diff.add_argument("new_file", help="Path to the newer .bib file.")
    p_diff.add_argument(
        "--format",
        choices=("terminal", "json", "markdown"),
        default="terminal",
        help="Output format (default: terminal).",
    )
    p_diff.add_argument(
        "--out", metavar="PATH", help="Write diff output to a file instead of stdout."
    )
    p_diff.set_defaults(func=_cmd_diff)

    p_rules = sub.add_parser("rules", help="List all built-in audit rules.")
    p_rules.set_defaults(func=_cmd_rules)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    func = args.func
    return int(func(args))
