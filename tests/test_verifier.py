"""Offline unit tests for live Crossref, OpenAlex, and arXiv verifier."""

from __future__ import annotations

import json
from pathlib import Path

from bibplumb.models import VerificationStatus
from bibplumb.parser import parse_bibtex
from bibplumb.verifier import HttpResponse, ScholarlyVerifier

ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/1706.03762v7</id>
    <published>2017-06-12T17:57:34Z</published>
    <title>Attention Is All You Need</title>
    <author><name>Ashish Vaswani</name></author>
  </entry>
</feed>
"""


def test_crossref_verified_and_cache(tmp_path: Path) -> None:
    calls: list[str] = []

    def fake_transport(url: str, _headers: dict[str, str], _timeout: float) -> HttpResponse:
        calls.append(url)
        payload = {
            "message": {
                "DOI": "10.1109/CVPR.2016.90",
                "title": ["Deep Residual Learning for Image Recognition"],
                "issued": {"date-parts": [[2016, 6]]},
                "author": [{"given": "Kaiming", "family": "He"}],
            }
        }
        return HttpResponse(status=200, body=json.dumps(payload))

    doc = parse_bibtex(
        """
        @inproceedings{he2016resnet,
          author = {He, Kaiming and Zhang, Xiangyu},
          title = {Deep Residual Learning for Image Recognition},
          booktitle = {CVPR},
          year = {2016},
          doi = {10.1109/CVPR.2016.90}
        }
        """
    )
    cache_file = tmp_path / "cache.json"
    v1 = ScholarlyVerifier(transport=fake_transport, delay_seconds=0.0, cache_path=cache_file)
    report1 = v1.verify_document(doc)
    assert len(calls) == 1
    assert report1.results[0].status == VerificationStatus.VERIFIED
    assert report1.results[0].source == "crossref"
    assert report1.results[0].year_match is True
    assert report1.results[0].first_author_match is True
    assert not report1.results[0].cached
    assert cache_file.exists()

    # Second run hits cache without any HTTP call.
    v2 = ScholarlyVerifier(transport=fake_transport, delay_seconds=0.0, cache_path=cache_file)
    report2 = v2.verify_document(doc)
    assert len(calls) == 1
    assert report2.results[0].status == VerificationStatus.VERIFIED
    assert report2.results[0].cached is True


def test_crossref_retraction_detected() -> None:
    def fake_transport(_url: str, _headers: dict[str, str], _timeout: float) -> HttpResponse:
        payload = {
            "message": {
                "DOI": "10.1000/retracted1",
                "title": ["Sample Study"],
                "issued": {"date-parts": [[2020]]},
                "author": [{"given": "Jane", "family": "Doe"}],
                "updated-by": [{"type": "retraction", "DOI": "10.1000/retraction-notice"}],
            }
        }
        return HttpResponse(status=200, body=json.dumps(payload))

    doc = parse_bibtex(
        """
        @article{ret1,
          author = {Doe, Jane},
          title = {Sample Study},
          journal = {J},
          year = {2020},
          doi = {10.1000/retracted1}
        }
        """
    )
    report = ScholarlyVerifier(transport=fake_transport, delay_seconds=0.0).verify_document(doc)
    res = report.results[0]
    assert res.status == VerificationStatus.RETRACTED
    assert res.retracted is True
    assert any("retraction" in n.lower() for n in res.notes)


def test_openalex_retraction_and_title_search() -> None:
    def fake_transport(url: str, _headers: dict[str, str], _timeout: float) -> HttpResponse:
        assert "api.openalex.org/works?search=" in url
        payload = {
            "results": [
                {
                    "id": "https://openalex.org/W123",
                    "doi": "https://doi.org/10.1000/oa-ret",
                    "title": "Retracted OpenAlex Paper",
                    "publication_year": 2021,
                    "is_retracted": True,
                    "authorships": [{"author": {"display_name": "Alex Smith"}}],
                }
            ]
        }
        return HttpResponse(status=200, body=json.dumps(payload))

    doc = parse_bibtex(
        """
        @article{oa1,
          author = {Smith, Alex},
          title = {Retracted OpenAlex Paper},
          journal = {J},
          year = {2021}
        }
        """
    )
    report = ScholarlyVerifier(transport=fake_transport, delay_seconds=0.0).verify_document(doc)
    res = report.results[0]
    assert res.status == VerificationStatus.RETRACTED
    assert res.source == "openalex"
    assert res.retracted is True


def test_arxiv_verification_and_mismatch() -> None:
    def fake_transport(url: str, _headers: dict[str, str], _timeout: float) -> HttpResponse:
        assert "export.arxiv.org/api/query" in url
        return HttpResponse(status=200, body=ARXIV_XML)

    doc_ok = parse_bibtex(
        """
        @inproceedings{v2017,
          author = {Vaswani, Ashish and Shazeer, Noam},
          title = {Attention Is All You Need},
          booktitle = {NeurIPS},
          year = {2017},
          eprint = {1706.03762},
          archiveprefix = {arXiv}
        }
        """
    )
    report_ok = ScholarlyVerifier(transport=fake_transport, delay_seconds=0.0).verify_document(
        doc_ok
    )
    assert report_ok.results[0].status == VerificationStatus.VERIFIED
    assert report_ok.results[0].source == "arxiv"

    doc_bad = parse_bibtex(
        """
        @inproceedings{v2017_wrong,
          author = {Wrong, Author},
          title = {Completely Different Paper Title},
          booktitle = {NeurIPS},
          year = {2025},
          eprint = {1706.03762},
          archiveprefix = {arXiv}
        }
        """
    )
    report_bad = ScholarlyVerifier(transport=fake_transport, delay_seconds=0.0).verify_document(
        doc_bad
    )
    res = report_bad.results[0]
    assert res.status == VerificationStatus.MISMATCH
    assert res.year_match is False
    assert res.first_author_match is False


def test_network_failure_marks_unverified_and_not_cached(tmp_path: Path) -> None:
    calls = 0

    def offline_transport(_url: str, _headers: dict[str, str], _timeout: float) -> HttpResponse:
        nonlocal calls
        calls += 1
        return HttpResponse(status=0, body="", error="Connection refused")

    doc = parse_bibtex(
        """
        @article{off1,
          author = {He, Kaiming},
          title = {Deep Residual Learning for Image Recognition},
          journal = {CVPR},
          year = {2016},
          doi = {10.1109/CVPR.2016.90}
        }
        """
    )
    cache_file = tmp_path / "offline_cache.json"
    report = ScholarlyVerifier(
        transport=offline_transport,
        delay_seconds=0.0,
        cache_path=cache_file,
    ).verify_document(doc)
    assert calls >= 1
    assert report.results[0].status == VerificationStatus.UNVERIFIED
    assert json.loads(cache_file.read_text(encoding="utf-8")) == {}
