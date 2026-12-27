"""Live scholarly metadata verifier (Crossref, OpenAlex, arXiv) using stdlib only."""

from __future__ import annotations

import difflib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bibplumb.checks import extract_arxiv_id, extract_first_author_surname, is_valid_doi
from bibplumb.models import (
    BibDocument,
    BibEntry,
    VerificationReport,
    VerificationResult,
    VerificationStatus,
)
from bibplumb.parser import normalize_doi

TITLE_MATCH_THRESHOLD = 0.85
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class HttpResponse:
    """Minimal HTTP response abstraction for clean offline testing."""

    status: int
    body: str
    error: str | None = None


HttpTransport = Callable[[str, dict[str, str], float], HttpResponse]


def default_http_transport(url: str, headers: dict[str, str], timeout: float) -> HttpResponse:
    """Fetch a URL using only Python's standard library ``urllib``."""
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
            return HttpResponse(status=int(resp.status), body=raw.decode(charset, errors="replace"))
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return HttpResponse(status=int(exc.code), body=body, error=str(exc))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return HttpResponse(status=0, body="", error=str(exc))


def _norm_title(title: str) -> str:
    cleaned = title.replace("{", "").replace("}", "").lower()
    cleaned = _NON_ALNUM_RE.sub(" ", cleaned)
    return _WS_RE.sub(" ", cleaned).strip()


def _title_similarity(local_title: str, remote_title: str) -> float:
    a = _norm_title(local_title)
    b = _norm_title(remote_title)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _surname_from_display_name(name: str) -> str:
    tokens = name.replace("{", "").replace("}", "").strip().split()
    if not tokens:
        return ""
    return _NON_ALNUM_RE.sub("", tokens[-1].lower())


def _extract_year(entry: BibEntry) -> str:
    y = entry.get("year").strip()
    if y:
        return y[:4]
    d = entry.get("date").strip()
    return d[:4] if len(d) >= 4 else ""


@dataclass(frozen=True)
class _CandidateRecord:
    source: str
    identifier: str
    title: str
    year: str | None
    first_author_surname: str | None
    first_author_display: str | None
    retracted: bool
    retraction_note: str | None = None


def _parse_crossref_message(msg: dict[str, Any], doi: str) -> _CandidateRecord:
    titles = msg.get("title") or []
    title = str(titles[0]) if isinstance(titles, list) and titles else ""

    year: str | None = None
    for date_key in ("published-print", "published-online", "issued", "created"):
        part = msg.get(date_key)
        if isinstance(part, dict):
            date_parts = part.get("date-parts")
            if (
                isinstance(date_parts, list)
                and date_parts
                and isinstance(date_parts[0], list)
                and date_parts[0]
            ):
                year = str(date_parts[0][0])
                break

    authors = msg.get("author") or []
    first_surname: str | None = None
    first_display: str | None = None
    if isinstance(authors, list) and authors and isinstance(authors[0], dict):
        fam = str(authors[0].get("family") or "").strip()
        giv = str(authors[0].get("given") or "").strip()
        first_display = f"{giv} {fam}".strip() or None
        first_surname = _NON_ALNUM_RE.sub("", fam.lower()) if fam else None

    retracted = False
    retraction_note: str | None = None
    updates = msg.get("update-to")
    if isinstance(updates, list):
        for upd in updates:
            if isinstance(upd, dict) and str(upd.get("type", "")).lower() == "retraction":
                retracted = True
                retraction_note = (
                    f"Crossref update-to retraction notice ({upd.get('DOI', 'unknown DOI')})."
                )
                break
    updated_by = msg.get("updated-by")
    if not retracted and isinstance(updated_by, list):
        for upd in updated_by:
            if isinstance(upd, dict) and str(upd.get("type", "")).lower() == "retraction":
                retracted = True
                retraction_note = (
                    f"Crossref updated-by retraction notice ({upd.get('DOI', 'unknown DOI')})."
                )
                break
    relation = msg.get("relation")
    if not retracted and isinstance(relation, dict) and relation.get("is-retracted-by"):
        retracted = True
        retraction_note = "Crossref relation indicates this work has been retracted."

    return _CandidateRecord(
        source="crossref",
        identifier=str(msg.get("DOI") or doi),
        title=title,
        year=year,
        first_author_surname=first_surname,
        first_author_display=first_display,
        retracted=retracted,
        retraction_note=retraction_note,
    )


def _parse_openalex_work(work: dict[str, Any]) -> _CandidateRecord:
    title = str(work.get("title") or work.get("display_name") or "")
    pub_year = work.get("publication_year")
    year = str(pub_year) if pub_year is not None else None
    doi = str(work.get("doi") or "")
    ident = normalize_doi(doi) if doi else str(work.get("id") or "")

    first_surname: str | None = None
    first_display: str | None = None
    authorships = work.get("authorships") or []
    if isinstance(authorships, list) and authorships and isinstance(authorships[0], dict):
        author_obj = authorships[0].get("author") or {}
        if isinstance(author_obj, dict):
            disp = str(author_obj.get("display_name") or "").strip()
            first_display = disp or None
            first_surname = _surname_from_display_name(disp) or None

    retracted = bool(work.get("is_retracted", False))
    note = "OpenAlex reports is_retracted=true." if retracted else None
    return _CandidateRecord(
        source="openalex",
        identifier=ident,
        title=title,
        year=year,
        first_author_surname=first_surname,
        first_author_display=first_display,
        retracted=retracted,
        retraction_note=note,
    )


def _parse_arxiv_atom(xml_text: str, arxiv_id: str) -> _CandidateRecord | None:
    root = ET.fromstring(xml_text)
    entry_el = root.find("atom:entry", ATOM_NS)
    if entry_el is None:
        return None
    title_el = entry_el.find("atom:title", ATOM_NS)
    title = _WS_RE.sub(" ", (title_el.text or "").strip()) if title_el is not None else ""
    if not title:
        return None

    published_el = entry_el.find("atom:published", ATOM_NS)
    year = (
        published_el.text.strip()[:4] if (published_el is not None and published_el.text) else None
    )

    first_display: str | None = None
    first_surname: str | None = None
    author_el = entry_el.find("atom:author", ATOM_NS)
    if author_el is not None:
        name_el = author_el.find("atom:name", ATOM_NS)
        if name_el is not None and name_el.text:
            first_display = name_el.text.strip()
            first_surname = _surname_from_display_name(first_display) or None

    id_el = entry_el.find("atom:id", ATOM_NS)
    ident = id_el.text.strip() if (id_el is not None and id_el.text) else f"arXiv:{arxiv_id}"
    return _CandidateRecord(
        source="arxiv",
        identifier=ident,
        title=title,
        year=year,
        first_author_surname=first_surname,
        first_author_display=first_display,
        retracted=False,
    )


def _evaluate_candidate(
    entry: BibEntry, candidate: _CandidateRecord, *, cached: bool
) -> VerificationResult:
    local_title = entry.get("title")
    local_year = _extract_year(entry)
    local_author = extract_first_author_surname(entry.get("author"))

    sim = _title_similarity(local_title, candidate.title) if local_title else None
    year_match: bool | None = None
    if local_year and candidate.year:
        year_match = local_year == candidate.year
    author_match: bool | None = None
    if local_author and candidate.first_author_surname:
        author_match = local_author == candidate.first_author_surname

    notes: list[str] = []
    if candidate.retracted:
        if candidate.retraction_note:
            notes.append(candidate.retraction_note)
        return VerificationResult(
            key=entry.key,
            line=entry.line,
            status=VerificationStatus.RETRACTED,
            source=candidate.source,
            identifier=candidate.identifier,
            title_similarity=sim,
            year_match=year_match,
            first_author_match=author_match,
            retracted=True,
            matched_title=candidate.title,
            matched_year=candidate.year,
            matched_author=candidate.first_author_display,
            notes=notes,
            cached=cached,
        )

    mismatches: list[str] = []
    if sim is not None and sim < TITLE_MATCH_THRESHOLD:
        mismatches.append(
            f"Title similarity {sim:.0%} below {TITLE_MATCH_THRESHOLD:.0%} threshold."
        )
    if year_match is False:
        mismatches.append(f"Year mismatch: local={local_year}, remote={candidate.year}.")
    if author_match is False:
        mismatches.append(
            f"First author mismatch: local='{local_author}', remote='{candidate.first_author_display}'."
        )

    status = VerificationStatus.MISMATCH if mismatches else VerificationStatus.VERIFIED
    notes.extend(mismatches)
    return VerificationResult(
        key=entry.key,
        line=entry.line,
        status=status,
        source=candidate.source,
        identifier=candidate.identifier,
        title_similarity=sim,
        year_match=year_match,
        first_author_match=author_match,
        retracted=False,
        matched_title=candidate.title,
        matched_year=candidate.year,
        matched_author=candidate.first_author_display,
        notes=notes,
        cached=cached,
    )


class ScholarlyVerifier:
    """Verify BibTeX entries against Crossref, OpenAlex, and arXiv."""

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        mailto: str | None = None,
        delay_seconds: float = 0.2,
        cache_path: str | Path | None = None,
        transport: HttpTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout = timeout
        self.mailto = mailto
        self.delay_seconds = delay_seconds
        self.cache_path = Path(cache_path) if cache_path is not None else None
        self.transport: HttpTransport = transport or default_http_transport
        self._sleep = sleep_fn
        self._last_request_made = False
        self._cache: dict[str, dict[str, Any]] = self._load_cache()

        ua = "bibplumb/0.1.0 (+https://github.com/mohiuddin-khan-shiam/bibplumb"
        if mailto:
            ua += f"; mailto:{mailto}"
        ua += ")"
        self._headers = {"User-Agent": ua, "Accept": "application/json, application/atom+xml"}

    def _load_cache(self) -> dict[str, dict[str, Any]]:
        if self.cache_path is None or not self.cache_path.exists():
            return {}
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return {}

    def save_cache(self) -> None:
        """Persist cached definitive verification records to disk."""
        if self.cache_path is None:
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self._cache, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    def _cache_key(self, entry: BibEntry) -> str:
        raw_doi = entry.get("doi").strip()
        if raw_doi and is_valid_doi(raw_doi):
            return f"doi:{normalize_doi(raw_doi).lower()}"
        arxiv_id = extract_arxiv_id(entry)
        if arxiv_id:
            return f"arxiv:{arxiv_id.lower()}"
        return f"title:{_norm_title(entry.get('title'))}|{_extract_year(entry)}"

    def _fetch(self, url: str) -> HttpResponse:
        if self._last_request_made and self.delay_seconds > 0:
            self._sleep(self.delay_seconds)
        self._last_request_made = True
        return self.transport(url, dict(self._headers), self.timeout)

    def _lookup_crossref_doi(self, doi: str) -> tuple[_CandidateRecord | None, str | None, bool]:
        """Returns ``(record, error_note, definitive_not_found)``."""
        url = f"https://api.crossref.org/works/{urllib.parse.quote(doi, safe='')}"
        resp = self._fetch(url)
        if resp.status == 200:
            try:
                payload = json.loads(resp.body)
                msg = payload.get("message")
                if isinstance(msg, dict):
                    return _parse_crossref_message(msg, doi), None, False
                return None, "Unexpected Crossref JSON structure.", False
            except json.JSONDecodeError as exc:
                return None, f"Invalid JSON from Crossref: {exc}", False
        if resp.status == 404:
            return None, f"DOI '{doi}' not found in Crossref (HTTP 404).", True
        detail = resp.error or f"HTTP {resp.status}"
        return None, f"Crossref request failed ({detail}).", False

    def _lookup_openalex_doi(self, doi: str) -> tuple[_CandidateRecord | None, str | None, bool]:
        url = f"https://api.openalex.org/works/https://doi.org/{urllib.parse.quote(doi, safe='/')}"
        if self.mailto:
            url += f"?mailto={urllib.parse.quote(self.mailto)}"
        resp = self._fetch(url)
        if resp.status == 200:
            try:
                payload = json.loads(resp.body)
                if isinstance(payload, dict) and payload.get("id"):
                    return _parse_openalex_work(payload), None, False
                return None, "Unexpected OpenAlex JSON structure.", False
            except json.JSONDecodeError as exc:
                return None, f"Invalid JSON from OpenAlex: {exc}", False
        if resp.status == 404:
            return None, f"DOI '{doi}' not found in OpenAlex (HTTP 404).", True
        detail = resp.error or f"HTTP {resp.status}"
        return None, f"OpenAlex request failed ({detail}).", False

    def _lookup_arxiv(self, arxiv_id: str) -> tuple[_CandidateRecord | None, str | None, bool]:
        url = f"https://export.arxiv.org/api/query?id_list={urllib.parse.quote(arxiv_id, safe='')}"
        resp = self._fetch(url)
        if resp.status == 200:
            try:
                rec = _parse_arxiv_atom(resp.body, arxiv_id)
                if rec is not None:
                    return rec, None, False
                return None, f"arXiv ID '{arxiv_id}' returned no entry.", True
            except ET.ParseError as exc:
                return None, f"Invalid XML from arXiv: {exc}", False
        if resp.status == 404:
            return None, f"arXiv ID '{arxiv_id}' not found (HTTP 404).", True
        detail = resp.error or f"HTTP {resp.status}"
        return None, f"arXiv request failed ({detail}).", False

    def _lookup_openalex_title(
        self, entry: BibEntry
    ) -> tuple[_CandidateRecord | None, str | None, bool]:
        title = entry.get("title").replace("{", "").replace("}", "").strip()
        if not title:
            return None, "Entry has no title for search.", True
        params = {"search": title, "per-page": "3"}
        if self.mailto:
            params["mailto"] = self.mailto
        url = f"https://api.openalex.org/works?{urllib.parse.urlencode(params)}"
        resp = self._fetch(url)
        if resp.status == 200:
            try:
                payload = json.loads(resp.body)
                results = payload.get("results") or []
                if not isinstance(results, list) or not results:
                    return None, "No matching work found in OpenAlex title search.", True
                best_rec: _CandidateRecord | None = None
                best_sim = -1.0
                for item in results:
                    if isinstance(item, dict):
                        rec = _parse_openalex_work(item)
                        sim = _title_similarity(title, rec.title)
                        if sim > best_sim:
                            best_sim = sim
                            best_rec = rec
                if best_rec is None:
                    return None, "No matching work found in OpenAlex title search.", True
                return best_rec, None, False
            except json.JSONDecodeError as exc:
                return None, f"Invalid JSON from OpenAlex: {exc}", False
        detail = resp.error or f"HTTP {resp.status}"
        return None, f"OpenAlex title search failed ({detail}).", False

    def verify_entry(self, entry: BibEntry) -> VerificationResult:
        """Verify a single :class:`BibEntry`, using cache when available."""
        ckey = self._cache_key(entry)
        cached_payload = self._cache.get(ckey)
        if isinstance(cached_payload, dict):
            rec = _CandidateRecord(
                source=str(cached_payload.get("source", "")),
                identifier=str(cached_payload.get("identifier", "")),
                title=str(cached_payload.get("title", "")),
                year=cached_payload.get("year"),
                first_author_surname=cached_payload.get("first_author_surname"),
                first_author_display=cached_payload.get("first_author_display"),
                retracted=bool(cached_payload.get("retracted", False)),
                retraction_note=cached_payload.get("retraction_note"),
            )
            return _evaluate_candidate(entry, rec, cached=True)

        notes: list[str] = []
        saw_network_failure = False
        saw_not_found = False

        raw_doi = entry.get("doi").strip()
        if raw_doi and is_valid_doi(raw_doi):
            doi = normalize_doi(raw_doi)
            cr_rec, err, not_found = self._lookup_crossref_doi(doi)
            if cr_rec is not None:
                self._store_cache(ckey, cr_rec)
                return _evaluate_candidate(entry, cr_rec, cached=False)
            if err:
                notes.append(err)
            saw_network_failure = saw_network_failure or not not_found
            saw_not_found = saw_not_found or not_found

            oa_rec, err, not_found = self._lookup_openalex_doi(doi)
            if oa_rec is not None:
                self._store_cache(ckey, oa_rec)
                return _evaluate_candidate(entry, oa_rec, cached=False)
            if err:
                notes.append(err)
            saw_network_failure = saw_network_failure or not not_found
            saw_not_found = saw_not_found or not_found

        arxiv_id = extract_arxiv_id(entry)
        if arxiv_id:
            ax_rec, err, not_found = self._lookup_arxiv(arxiv_id)
            if ax_rec is not None:
                self._store_cache(ckey, ax_rec)
                return _evaluate_candidate(entry, ax_rec, cached=False)
            if err:
                notes.append(err)
            saw_network_failure = saw_network_failure or not not_found
            saw_not_found = saw_not_found or not_found

        if entry.get("title").strip():
            title_rec, err, not_found = self._lookup_openalex_title(entry)
            if title_rec is not None:
                self._store_cache(ckey, title_rec)
                return _evaluate_candidate(entry, title_rec, cached=False)
            if err:
                notes.append(err)
            saw_network_failure = saw_network_failure or not not_found
            saw_not_found = saw_not_found or not_found

        if saw_network_failure:
            return VerificationResult(
                key=entry.key,
                line=entry.line,
                status=VerificationStatus.UNVERIFIED,
                notes=notes or ["Verification could not complete due to network error."],
            )
        if saw_not_found:
            return VerificationResult(
                key=entry.key,
                line=entry.line,
                status=VerificationStatus.NOT_FOUND,
                notes=notes or ["No matching scholarly record found."],
            )
        return VerificationResult(
            key=entry.key,
            line=entry.line,
            status=VerificationStatus.UNVERIFIED,
            notes=notes or ["Entry lacks DOI, arXiv ID, and title for verification."],
        )

    def _store_cache(self, ckey: str, rec: _CandidateRecord) -> None:
        self._cache[ckey] = {
            "source": rec.source,
            "identifier": rec.identifier,
            "title": rec.title,
            "year": rec.year,
            "first_author_surname": rec.first_author_surname,
            "first_author_display": rec.first_author_display,
            "retracted": rec.retracted,
            "retraction_note": rec.retraction_note,
        }

    def verify_document(self, doc: BibDocument) -> VerificationReport:
        """Verify all entries in a :class:`BibDocument` and save cache if configured."""
        results = [self.verify_entry(entry) for entry in doc.entries]
        self.save_cache()
        return VerificationReport(file=doc.source, results=results)
