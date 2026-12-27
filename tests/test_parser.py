"""Tests for bibplumb parser and canonical formatter."""

from __future__ import annotations

from bibplumb.parser import format_document, normalize_doi, normalize_pages, parse_bibtex


def test_parse_nested_braces_quotes_bare_year_and_trailing_comma() -> None:
    text = """
    @inproceedings{devlin2019bert,
      author = "Devlin, Jacob and Chang, Ming-Wei",
      title = {{BERT}: Pre-training of {Deep {Bidirectional}} Transformers},
      booktitle = "Proc. {NAACL-HLT}",
      pages = {4171-4186},
      year = 2019,
      doi = {https://doi.org/10.18653/v1/N19-1423},
    }
    """
    doc = parse_bibtex(text)
    assert doc.issues == []
    assert len(doc.entries) == 1
    entry = doc.entries[0]
    assert entry.entry_type == "inproceedings"
    assert entry.key == "devlin2019bert"
    assert entry.line == 2
    assert entry.get("year") == "2019"
    assert "{Deep {Bidirectional}}" in entry.get("title")
    assert entry.get("booktitle") == "Proc. {NAACL-HLT}"


def test_parse_string_macros_and_concatenation() -> None:
    text = """
    @string{jmlr = {Journal of Machine Learning Research}}
    @string{pfx = "Proc. of "}
    @article{s2014,
      author = {Srivastava, Nitish},
      title = {Dropout},
      journal = jmlr,
      note = pfx # "ICML",
      month = jan,
      year = 2014
    }
    """
    doc = parse_bibtex(text)
    assert doc.issues == []
    entry = doc.entries[0]
    assert entry.get("journal") == "Journal of Machine Learning Research"
    assert entry.get("note") == "Proc. of ICML"
    assert entry.get("month") == "jan"
    assert "journal" in entry.field_is_bare
    assert "month" in entry.field_is_bare


def test_parse_comment_preamble_and_escaped_chars() -> None:
    text = r"""
    @preamble{"\newcommand{\foo}{bar}"}
    @comment{This is a block comment}
    % A line comment
    @article{esc2020,
      author = {O'Brien, Alex and Smith, Pat},
      title = {Handling \{Braces\}, \"Quotes\" and 100\% Accuracy},
      journal = {Test \& Journal},
      year = {2020}
    }
    """
    doc = parse_bibtex(text)
    assert doc.issues == []
    assert len(doc.preambles) == 1
    assert len(doc.comments) == 1
    assert len(doc.entries) == 1
    assert r"\{Braces\}" in doc.entries[0].get("title")


def test_malformed_entry_reports_diagnostics_and_recovers() -> None:
    text = """
    @article{,
      title = {Missing Key},
      year = {2020}
    }
    @article{broken_unclosed,
      author = {Alice},
      title = {Unclosed Brace
    @article{valid_after,
      author = {Bob},
      title = {Recovered Entry},
      journal = {J},
      year = {2022}
    }
    """
    doc = parse_bibtex(text)
    assert len(doc.issues) >= 1
    keys = [e.key for e in doc.entries]
    assert "valid_after" in keys


def test_canonical_format_normalization_and_idempotency() -> None:
    text = """
    @ARTICLE{z_key,
      year = 2020,
      doi = {https://dx.doi.org/10.1000/XYZ},
      pages = {10\u201325},
      journal = {Example Journal},
      title = {Second Entry},
      author = {Zed, Ann},
      custom_z = {last},
      custom_a = {first},
    }
    @INPROCEEDINGS{a_key,
      YEAR = {2019},
      PAGES = {1-9},
      BOOKTITLE = {Conf},
      TITLE = {First   Entry
        With Wrap},
      AUTHOR = {Ada, Byron},
    }
    """
    first_doc = parse_bibtex(text)
    formatted_once = format_document(first_doc, sort_keys=True)
    second_doc = parse_bibtex(formatted_once)
    formatted_twice = format_document(second_doc, sort_keys=True)

    assert formatted_once == formatted_twice
    assert formatted_once.index("@inproceedings{a_key,") < formatted_once.index("@article{z_key,")
    assert "doi = {10.1000/XYZ}" in formatted_once
    assert "pages = {10--25}" in formatted_once
    assert "pages = {1--9}" in formatted_once
    assert "title = {First Entry With Wrap}" in formatted_once
    assert "  author = {Zed, Ann}," in formatted_once
    assert formatted_once.index("custom_a") < formatted_once.index("custom_z")
    assert formatted_once.endswith("\n")
    assert not formatted_once.endswith("\n\n")


def test_format_preserves_string_macros_and_idempotent() -> None:
    text = """
    @string{cvpr = {Proceedings of CVPR}}
    @inproceedings{he2016,
      author = {He, Kaiming},
      title = {Deep Residual Learning},
      booktitle = cvpr,
      pages = {770-778},
      year = 2016
    }
    """
    once = format_document(parse_bibtex(text))
    twice = format_document(parse_bibtex(once))
    assert once == twice
    assert "booktitle = cvpr," in once
    assert "@string{cvpr = {Proceedings of CVPR}}" in once


def test_normalize_helpers() -> None:
    assert normalize_doi("https://doi.org/10.1109/CVPR.2016.90") == "10.1109/CVPR.2016.90"
    assert normalize_doi("http://dx.doi.org/10.1000/test") == "10.1000/test"
    assert normalize_doi("doi: 10.1000/test") == "10.1000/test"
    assert normalize_pages("770-778") == "770--778"
    assert normalize_pages("770\u2013778") == "770--778"
    assert normalize_pages("770\u2014778") == "770--778"
    assert normalize_pages("770--778") == "770--778"
    assert normalize_pages("12-15, 20-25") == "12--15, 20--25"
