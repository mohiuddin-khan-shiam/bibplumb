"""Tests for terminal, JSON, Markdown, SARIF, and diff reporters."""

from __future__ import annotations

import json

from bibplumb.checks import audit_document, diff_documents
from bibplumb.models import VerificationReport, VerificationResult, VerificationStatus
from bibplumb.parser import parse_bibtex
from bibplumb.reporters import format_audit, format_diff, format_verification


def test_audit_reporters_all_formats() -> None:
    doc = parse_bibtex(
        """
        @article{bad,
          author = {Doe, Jane},
          title = {BERT Study TODO},
          year = {2099},
          doi = {invalid}
        }
        """
    )
    report = audit_document(doc, current_year=2026)

    term = format_audit(report, "terminal")
    assert "BP002" in term
    assert "BP003" in term

    js = json.loads(format_audit(report, "json"))
    assert js["summary"]["errors"] >= 2
    assert len(js["findings"]) == len(report.findings)

    md = format_audit(report, "markdown")
    assert "| Line | Severity | Rule |" in md
    assert "`BP003`" in md

    sarif = json.loads(format_audit(report, "sarif"))
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["tool"]["driver"]["name"] == "bibplumb"
    assert len(sarif["runs"][0]["results"]) == len(report.findings)


def test_verification_and_diff_reporters() -> None:
    vr = VerificationReport(
        file="refs.bib",
        results=[
            VerificationResult(
                key="k1",
                line=1,
                status=VerificationStatus.VERIFIED,
                source="crossref",
                title_similarity=1.0,
                year_match=True,
                first_author_match=True,
            ),
            VerificationResult(
                key="k2",
                line=10,
                status=VerificationStatus.RETRACTED,
                source="openalex",
                retracted=True,
                notes=["OpenAlex reports is_retracted=true."],
            ),
        ],
    )
    assert "VERIFIED" in format_verification(vr, "terminal")
    assert json.loads(format_verification(vr, "json"))["summary"]["retracted"] == 1
    assert "retracted" in format_verification(vr, "markdown")
    sarif = json.loads(format_verification(vr, "sarif"))
    assert sarif["runs"][0]["results"][0]["ruleId"] == "BV-RETRACTED"

    d = diff_documents(
        parse_bibtex("@article{a, author={X}, title={T}, journal={J}, year={2020}}"),
        parse_bibtex("@article{b, author={Y}, title={T2}, journal={J}, year={2021}}"),
    )
    assert "+ b" in format_diff(d, "terminal")
    assert "- a" in format_diff(d, "terminal")
    assert json.loads(format_diff(d, "json"))["summary"]["added"] == 1
    assert "### Added" in format_diff(d, "markdown")
