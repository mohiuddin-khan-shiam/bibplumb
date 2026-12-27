"""CLI integration and exit-code tests for bibplumb."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from bibplumb.cli import main

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "bibplumb 0.1.0" in capsys.readouterr().out


def test_cli_rules(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["rules"])
    out = capsys.readouterr().out
    assert code == 0
    for rule_id in ("BP001", "BP002", "BP003", "BP004", "BP005", "BP006", "BP007", "BP008"):
        assert rule_id in out


def test_cli_check_clean_and_manuscript(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "check",
            str(EXAMPLES_DIR / "sample_clean.bib"),
            "--manuscript",
            str(EXAMPLES_DIR / "sample_paper.tex"),
            "--fail-on",
            "warn",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "PASS:" in out


def test_cli_check_issues_exits_nonzero_and_writes_sarif(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out_sarif = tmp_path / "report.sarif"
    code = main(
        [
            "check",
            str(EXAMPLES_DIR / "sample_issues.bib"),
            "--format",
            "sarif",
            "--out",
            str(out_sarif),
        ]
    )
    assert code == 1
    _ = capsys.readouterr()
    data = json.loads(out_sarif.read_text(encoding="utf-8"))
    assert data["version"] == "2.1.0"
    assert len(data["runs"][0]["results"]) > 0


def test_cli_format_check_and_write_idempotent(tmp_path: Path) -> None:
    clean_path = EXAMPLES_DIR / "sample_clean.bib"
    assert main(["format", "--check", str(clean_path)]) == 0

    work_bib = tmp_path / "messy.bib"
    shutil.copy(EXAMPLES_DIR / "sample_issues.bib", work_bib)
    assert main(["format", "--check", str(work_bib)]) == 1
    assert main(["format", "--write", "--sort-keys", str(work_bib)]) == 0
    assert main(["format", "--check", "--sort-keys", str(work_bib)]) == 0


def test_cli_diff_json(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "diff",
            str(EXAMPLES_DIR / "sample_clean.bib"),
            str(EXAMPLES_DIR / "sample_issues.bib"),
            "--format",
            "json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert "summary" in payload


def test_cli_missing_file_returns_2() -> None:
    assert main(["check", "does_not_exist.bib"]) == 2
    assert main(["format", "does_not_exist.bib"]) == 2
    assert main(["verify", "does_not_exist.bib"]) == 2
    assert main(["diff", "a.bib", "b.bib"]) == 2
