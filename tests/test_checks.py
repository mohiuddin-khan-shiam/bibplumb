"""Tests for offline audit rules BP001-BP008 and diff_documents."""

from __future__ import annotations

from pathlib import Path

from bibplumb.checks import (
    audit_document,
    diff_documents,
    is_valid_arxiv_id,
    is_valid_doi,
)
from bibplumb.models import Severity
from bibplumb.parser import parse_bibtex, parse_file

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def _rules(bib: str, **kwargs: object) -> set[str]:
    doc = parse_bibtex(bib)
    report = audit_document(doc, current_year=2026, **kwargs)  # type: ignore[arg-type]
    return {f.rule for f in report.findings}


def test_sample_clean_has_zero_findings() -> None:
    doc = parse_file(EXAMPLES_DIR / "sample_clean.bib")
    report = audit_document(doc, current_year=2026)
    assert report.findings == []
    assert report.error_count == 0
    assert report.warning_count == 0


def test_bp001_duplicate_keys_case_insensitive() -> None:
    bib = """
    @article{Smith2020, author={A}, title={One}, journal={J}, year={2020}}
    @article{smith2020, author={B}, title={Two}, journal={K}, year={2021}}
    """
    assert "BP001" in _rules(bib)


def test_bp002_missing_required_fields() -> None:
    bib = """
    @article{a1, author={A}, title={Only Author and Title}}
    @phdthesis{t1, author={B}, title={Thesis Title}, year={2021}}
    @techreport{r1, title={Report}, year={2022}}
    """
    report = audit_document(parse_bibtex(bib), current_year=2026)
    bp002 = [f for f in report.findings if f.rule == "BP002"]
    assert any(f.key == "a1" and f.field_name == "journal" for f in bp002)
    assert any(f.key == "a1" and f.field_name == "year" for f in bp002)
    assert any(f.key == "t1" and f.field_name == "school" for f in bp002)
    assert any(f.key == "r1" and f.field_name == "institution" for f in bp002)


def test_bp003_doi_and_arxiv_validation() -> None:
    assert is_valid_doi("10.1109/CVPR.2016.90")
    assert is_valid_doi("https://doi.org/10.18653/v1/N19-1423")
    assert not is_valid_doi("10.12/abc")
    assert not is_valid_doi("not-a-doi")

    assert is_valid_arxiv_id("1706.03762")
    assert is_valid_arxiv_id("1706.03762v7")
    assert is_valid_arxiv_id("cs/0601001")
    assert is_valid_arxiv_id("math.GT/0309136v2")
    assert not is_valid_arxiv_id("1713.12345")  # invalid month
    assert not is_valid_arxiv_id("1706.12")  # too short

    bib = """
    @article{bad1, author={A}, title={T}, journal={J}, year={2020}, doi={bad/doi}}
    @misc{bad2, author={B}, title={T2}, year={2020}, eprint={2099.12}, archiveprefix={arXiv}}
    """
    report = audit_document(parse_bibtex(bib), current_year=2026)
    bp003 = [f for f in report.findings if f.rule == "BP003"]
    assert {f.key for f in bp003} == {"bad1", "bad2"}


def test_bp004_duplicate_doi() -> None:
    bib = """
    @article{k1, author={A}, title={First}, journal={J}, year={2020}, doi={https://doi.org/10.1000/ABC}}
    @article{k2, author={B}, title={Second}, journal={K}, year={2021}, doi={10.1000/abc}}
    """
    assert "BP004" in _rules(bib)


def test_bp005_fuzzy_duplicate_detection() -> None:
    bib = """
    @inproceedings{he2016a,
      author = {He, Kaiming and Zhang, Xiangyu},
      title = {Deep Residual Learning for Image Recognition},
      booktitle = {CVPR},
      year = {2016}
    }
    @inproceedings{he2016b,
      author = {He, Kaiming and Zhang, Xiangyu},
      title = {Deep Residual Learning for Image Recognition (Camera Ready)},
      booktitle = {CVPR},
      year = {2016}
    }
    """
    assert "BP005" in _rules(bib)


def test_bp006_year_and_pages_checks() -> None:
    bib = """
    @article{y1, author={A}, title={T}, journal={J}, year={soon}, pages={10-20}}
    @article{y2, author={B}, title={T}, journal={J}, year={2099}, pages={50--10}}
    @article{y3, author={C}, title={T}, journal={J}, year={1200}, pages={---}}
    """
    report = audit_document(parse_bibtex(bib), current_year=2026)
    bp006 = [f for f in report.findings if f.rule == "BP006"]
    assert len(bp006) == 6


def test_bp007_caps_empty_and_placeholders() -> None:
    bib = """
    @article{q1,
      author = {Doe, Jane},
      title = {Benchmarking BERT and PyTorch for {DNA} Analysis},
      journal = {TODO},
      year = {2024},
      note = {}
    }
    """
    report = audit_document(parse_bibtex(bib), current_year=2026)
    bp007 = [f for f in report.findings if f.rule == "BP007"]
    messages = " | ".join(f.message for f in bp007)
    assert "TODO" in messages
    assert "Empty field 'note'" in messages
    assert "BERT" in messages
    assert "PyTorch" in messages
    assert "DNA" not in messages  # protected by braces


def test_bp008_manuscript_tex_and_md_crosscheck(tmp_path: Path) -> None:
    bib = """
    @article{used1, author={A}, title={Used}, journal={J}, year={2020}}
    @article{unused1, author={B}, title={Unused}, journal={J}, year={2021}}
    """
    tex_file = tmp_path / "paper.tex"
    tex_file.write_text(
        "See \\cite{used1} and \\citep{missing_tex}.\n% \\cite{ignored_comment}\n",
        encoding="utf-8",
    )
    md_file = tmp_path / "notes.md"
    md_file.write_text(
        "Compare [@used1; @missing_md].\n```\n[@inside_fence]\n```\n",
        encoding="utf-8",
    )

    report = audit_document(parse_bibtex(bib), manuscripts=[tex_file, md_file], current_year=2026)
    bp008 = [f for f in report.findings if f.rule == "BP008"]
    errors = {f.key for f in bp008 if f.severity == Severity.ERROR}
    warnings = {f.key for f in bp008 if f.severity == Severity.WARNING}
    assert errors == {"missing_tex", "missing_md"}
    assert warnings == {"unused1"}


def test_diff_documents() -> None:
    old_doc = parse_bibtex(
        """
        @article{same, author={A}, title={Same}, journal={J}, year={2020}}
        @article{mod, author={B}, title={Old Title}, journal={J}, year={2020}}
        @article{gone, author={C}, title={Gone}, journal={J}, year={2019}}
        """
    )
    new_doc = parse_bibtex(
        """
        @article{same, author={A}, title={Same}, journal={J}, year={2020}}
        @article{mod, author={B}, title={New Title}, journal={J}, year={2021}}
        @article{added, author={D}, title={Added}, journal={J}, year={2024}}
        """
    )
    diff = diff_documents(old_doc, new_doc)
    assert diff.added == ["added"]
    assert diff.removed == ["gone"]
    assert diff.unchanged_count == 1
    assert len(diff.modified) == 1
    assert diff.modified[0].key == "mod"
    assert {c.field_name for c in diff.modified[0].changes} == {"title", "year"}
