"""Offline structural, quality, diff, and manuscript cross-check audits."""

from __future__ import annotations

import datetime as _dt
import difflib
import re
from pathlib import Path

from bibplumb.models import (
    AuditReport,
    BibDocument,
    BibEntry,
    DiffResult,
    EntryDiff,
    FieldChange,
    Finding,
    Severity,
)
from bibplumb.parser import normalize_doi, normalize_pages, parse_bibtex

# Required fields per entry type. Tuples represent alternatives (any one satisfies).
REQUIRED_FIELDS: dict[str, tuple[tuple[str, ...], ...]] = {
    "article": (("author",), ("title",), ("journal", "journaltitle"), ("year", "date")),
    "inproceedings": (("author",), ("title",), ("booktitle",), ("year", "date")),
    "conference": (("author",), ("title",), ("booktitle",), ("year", "date")),
    "book": (("author", "editor"), ("title",), ("publisher",), ("year", "date")),
    "incollection": (("author",), ("title",), ("booktitle",), ("publisher",), ("year", "date")),
    "inbook": (
        ("author", "editor"),
        ("title",),
        ("chapter", "pages"),
        ("publisher",),
        ("year", "date"),
    ),
    "phdthesis": (("author",), ("title",), ("school", "institution"), ("year", "date")),
    "mastersthesis": (("author",), ("title",), ("school", "institution"), ("year", "date")),
    "thesis": (("author",), ("title",), ("school", "institution"), ("year", "date")),
    "techreport": (("author",), ("title",), ("institution",), ("year", "date")),
    "report": (("author",), ("title",), ("institution",), ("year", "date")),
    "proceedings": (("title",), ("year", "date")),
    "booklet": (("title",),),
    "manual": (("title",),),
    "unpublished": (("author",), ("title",), ("note",)),
    "misc": (("title",), ("year", "date")),
    "online": (("title",), ("year", "date")),
    "software": (("title",), ("year", "date")),
    "dataset": (("title",), ("year", "date")),
}

_DOI_RE = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Za-z0-9]+$")
_ARXIV_NEW_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})\.\d{4,5}(?:v\d+)?$")
_ARXIV_OLD_RE = re.compile(r"^[a-z-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?$")
_ARXIV_URL_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/([^?#\s]+?)(?:\.pdf)?$", re.IGNORECASE)

_YEAR_RE = re.compile(r"^\d{4}$")
_DATE_RE = re.compile(r"^(\d{4})(?:-\d{2}(?:-\d{2})?)?(?:/.*)?$")
_PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|XXXX+)\b|\?\?\?|INSERT_[A-Z_]*", re.IGNORECASE)
_PURE_NUM_RANGE_RE = re.compile(r"^\s*(\d+)\s*(?:--+|-|[\u2013\u2014])\s*(\d+)\s*$")
_SINGLE_HYPHEN_PAGES_RE = re.compile(r"(?<=[0-9A-Za-z])\s*(?:-|[\u2013\u2014])\s*(?=[0-9A-Za-z])")
_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_WHITESPACE_RE = re.compile(r"\s+")

_TEX_CITE_RE = re.compile(
    r"\\(?:no|auto|text|paren|foot|full|super|smart|cite)?cite(?:[tp]|alp|alt|author|year|num|yearpar)?\*?"
    r"(?:\s*\[[^\]]*\])*\s*\{([^}]*)\}",
    re.IGNORECASE,
)
_MD_BRACKET_CITE_RE = re.compile(r"\[[^\]]*@([A-Za-z0-9_.:+-]+)[^\]]*\]")
_MD_KEY_RE = re.compile(r"-?@([A-Za-z0-9_.:+-]+)")


def is_valid_doi(doi: str) -> bool:
    """Return True if ``doi`` (after stripping URL/scheme prefixes) matches DOI syntax."""
    normalized = normalize_doi(doi)
    return bool(normalized) and _DOI_RE.match(normalized) is not None


def is_valid_arxiv_id(raw: str) -> bool:
    """Return True if ``raw`` is a syntactically valid modern or legacy arXiv identifier."""
    cleaned = raw.strip()
    if cleaned.lower().startswith("arxiv:"):
        cleaned = cleaned[6:].strip()
    m = _ARXIV_NEW_RE.match(cleaned)
    if m:
        month = int(m.group("mm"))
        return 1 <= month <= 12
    return _ARXIV_OLD_RE.match(cleaned) is not None


def extract_arxiv_id(entry: BibEntry) -> str | None:
    """Extract an arXiv ID from ``eprint``, ``arxivid``, or ``url`` if present."""
    arxivid = entry.get("arxivid").strip()
    if arxivid:
        return arxivid[6:].strip() if arxivid.lower().startswith("arxiv:") else arxivid

    eprint = entry.get("eprint").strip()
    prefix = entry.get("archiveprefix").strip().lower()
    if eprint and (
        prefix == "arxiv" or eprint.lower().startswith("arxiv:") or is_valid_arxiv_id(eprint)
    ):
        return eprint[6:].strip() if eprint.lower().startswith("arxiv:") else eprint

    url = entry.get("url").strip()
    if url:
        m = _ARXIV_URL_RE.search(url)
        if m:
            return m.group(1)
    return None


def _normalize_text_for_fuzzy(value: str) -> str:
    no_braces = value.replace("{", "").replace("}", "")
    cleaned = _ALNUM_RE.sub(" ", no_braces.lower())
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def extract_first_author_surname(author_field: str) -> str:
    """Extract the lowercased surname of the first author in a BibTeX author field."""
    if not author_field.strip():
        return ""
    first = re.split(r"\s+and\s+", author_field.strip(), maxsplit=1, flags=re.IGNORECASE)[0]
    first = first.replace("{", "").replace("}", "").strip()
    if not first:
        return ""
    if "," in first:
        surname = first.split(",", maxsplit=1)[0].strip()
    else:
        tokens = first.split()
        surname = tokens[-1] if tokens else ""
    return _ALNUM_RE.sub("", surname.lower())


def _find_unprotected_caps(title: str) -> list[str]:
    """Find acronyms or CamelCase words outside ``{...}`` after sentence starts."""
    flagged: list[str] = []
    # Build segments outside brace depth > 0 while tracking brace depth.
    segments: list[str] = []
    depth = 0
    escaped = False
    buf: list[str] = []
    for ch in title:
        if escaped:
            if depth == 0:
                buf.append(ch)
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == "{":
            if depth == 0 and buf:
                segments.append("".join(buf))
                buf = []
            depth += 1
            continue
        if ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0:
                    segments.append(" \x00 ")  # placeholder for protected token
            continue
        if depth == 0:
            buf.append(ch)
    if buf:
        segments.append("".join(buf))

    full = "".join(segments)
    # Split into sentence-like chunks after :, ?, !, .
    word_idx = 0
    after_delim = True
    for token in re.split(r"(\s+|[:?!])", full):
        if not token or token.isspace():
            continue
        if token in {":", "?", "!"}:
            after_delim = True
            continue
        if token == "\x00":
            word_idx += 1
            after_delim = False
            continue
        stripped = token.strip(".,;()[]\"'")
        if not stripped or not stripped.isalpha():
            word_idx += 1
            after_delim = False
            continue

        is_acronym = len(stripped) >= 2 and stripped.isupper()
        is_camel = any(c.isupper() for c in stripped[1:]) and not stripped.isupper()

        # Skip normal sentence-initial capitalized words, but still flag acronyms/CamelCase.
        if (is_acronym or is_camel) and stripped not in flagged:
            flagged.append(stripped)
        word_idx += 1
        after_delim = False
        _ = word_idx
        _ = after_delim

    return flagged


def _strip_tex_comments(content: str) -> str:
    lines: list[str] = []
    for line in content.splitlines():
        escaped = False
        cut = len(line)
        for i, ch in enumerate(line):
            if escaped:
                escaped = False
                continue
            if ch == "\\":
                escaped = True
                continue
            if ch == "%":
                cut = i
                break
        lines.append(line[:cut])
    return "\n".join(lines)


def _strip_md_code_fences(content: str) -> str:
    out: list[str] = []
    fence: str | None = None
    for line in content.splitlines():
        stripped = line.lstrip()
        if fence is None:
            if stripped.startswith("```"):
                fence = "```"
                continue
            if stripped.startswith("~~~"):
                fence = "~~~"
                continue
            out.append(line)
        else:
            if stripped.startswith(fence):
                fence = None
    return "\n".join(out)


def extract_manuscript_citations(path: str | Path) -> tuple[set[str], bool]:
    """Extract cited keys from a ``.tex`` or ``.md`` manuscript.

    Returns ``(cited_keys, has_nocite_star)``.
    """
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    suffix = p.suffix.lower()
    keys: set[str] = set()
    nocite_star = False

    if suffix == ".md" or suffix == ".markdown":
        cleaned = _strip_md_code_fences(text)
        for match in _MD_BRACKET_CITE_RE.finditer(cleaned):
            block = match.group(0)
            for key_match in _MD_KEY_RE.finditer(block):
                keys.add(key_match.group(1).strip())
        # Also allow LaTeX cite macros embedded in Markdown.
        for match in _TEX_CITE_RE.finditer(cleaned):
            for raw_key in match.group(1).split(","):
                k = raw_key.strip()
                if k == "*":
                    nocite_star = True
                elif k:
                    keys.add(k)
    else:
        cleaned = _strip_tex_comments(text)
        for match in _TEX_CITE_RE.finditer(cleaned):
            for raw_key in match.group(1).split(","):
                k = raw_key.strip()
                if k == "*":
                    nocite_star = True
                elif k:
                    keys.add(k)

    return keys, nocite_star


def audit_document(
    doc: BibDocument,
    *,
    manuscripts: list[str | Path] | None = None,
    current_year: int | None = None,
) -> AuditReport:
    """Run all offline audit rules (BP000-BP008) on a parsed :class:`BibDocument`."""
    if current_year is None:
        current_year = _dt.date.today().year

    findings: list[Finding] = []
    source = doc.source

    # BP000: parser syntax/recovery issues
    for issue in doc.issues:
        findings.append(
            Finding(
                rule="BP000",
                severity=issue.severity,
                message=issue.message,
                file=source,
                line=issue.line,
                column=issue.column,
            )
        )

    # BP001: duplicate citation keys (case-insensitive)
    seen_keys: dict[str, BibEntry] = {}
    for entry in doc.entries:
        lk = entry.key.lower()
        if lk in seen_keys:
            first = seen_keys[lk]
            findings.append(
                Finding(
                    rule="BP001",
                    severity=Severity.ERROR,
                    message=f"Duplicate citation key '{entry.key}' (first defined at line {first.line} as '{first.key}').",
                    file=source,
                    line=entry.line,
                    key=entry.key,
                    suggestion=f"Rename or merge '{entry.key}' with '{first.key}'.",
                )
            )
        else:
            seen_keys[lk] = entry

    # Track normalized DOIs for BP004
    seen_dois: dict[str, BibEntry] = {}
    # Precompute title/author/year for BP005
    meta_records: list[tuple[BibEntry, str, str, str]] = []

    for entry in doc.entries:
        # BP002: missing required fields
        req_groups = REQUIRED_FIELDS.get(entry.entry_type.lower())
        if req_groups:
            present = {k for k, v in entry.fields.items() if v.strip()}
            for group in req_groups:
                if not any(field_name in present for field_name in group):
                    label = " or ".join(group)
                    findings.append(
                        Finding(
                            rule="BP002",
                            severity=Severity.ERROR,
                            message=f"Entry '{entry.key}' (@{entry.entry_type}) is missing required field '{label}'.",
                            file=source,
                            line=entry.line,
                            key=entry.key,
                            field_name=group[0],
                            suggestion=f"Add the '{group[0]}' field to '{entry.key}'.",
                        )
                    )

        # BP003: malformed DOI or invalid arXiv ID
        raw_doi = entry.get("doi").strip()
        if raw_doi:
            norm_doi = normalize_doi(raw_doi)
            if not is_valid_doi(norm_doi):
                findings.append(
                    Finding(
                        rule="BP003",
                        severity=Severity.ERROR,
                        message=f"Malformed DOI '{raw_doi}' in entry '{entry.key}'.",
                        file=source,
                        line=entry.field_lines.get("doi", entry.line),
                        key=entry.key,
                        field_name="doi",
                        suggestion="Use a valid DOI matching 10.xxxx/...",
                    )
                )
            else:
                # BP004: duplicate DOIs across distinct entries
                ldoi = norm_doi.lower()
                if ldoi in seen_dois:
                    first = seen_dois[ldoi]
                    findings.append(
                        Finding(
                            rule="BP004",
                            severity=Severity.ERROR,
                            message=f"Duplicate DOI '{norm_doi}' in entry '{entry.key}' (already used by '{first.key}' at line {first.line}).",
                            file=source,
                            line=entry.field_lines.get("doi", entry.line),
                            key=entry.key,
                            field_name="doi",
                            suggestion=f"Deduplicate '{entry.key}' and '{first.key}'.",
                        )
                    )
                else:
                    seen_dois[ldoi] = entry

        eprint = entry.get("eprint").strip()
        prefix = entry.get("archiveprefix").strip().lower()
        arxivid = entry.get("arxivid").strip()
        if arxivid and not is_valid_arxiv_id(arxivid):
            findings.append(
                Finding(
                    rule="BP003",
                    severity=Severity.ERROR,
                    message=f"Invalid arXiv identifier '{arxivid}' in entry '{entry.key}'.",
                    file=source,
                    line=entry.field_lines.get("arxivid", entry.line),
                    key=entry.key,
                    field_name="arxivid",
                    suggestion="Use YYMM.NNNNN or archive/YYMMNNN format.",
                )
            )
        elif eprint and prefix == "arxiv" and not is_valid_arxiv_id(eprint):
            findings.append(
                Finding(
                    rule="BP003",
                    severity=Severity.ERROR,
                    message=f"Invalid arXiv eprint '{eprint}' in entry '{entry.key}'.",
                    file=source,
                    line=entry.field_lines.get("eprint", entry.line),
                    key=entry.key,
                    field_name="eprint",
                    suggestion="Use YYMM.NNNNN or archive/YYMMNNN format.",
                )
            )

        # BP006: invalid/suspicious year or malformed pages
        raw_year = entry.get("year").strip()
        if raw_year:
            year_line = entry.field_lines.get("year", entry.line)
            if not _YEAR_RE.match(raw_year):
                findings.append(
                    Finding(
                        rule="BP006",
                        severity=Severity.WARNING,
                        message=f"Non-numeric or malformed year '{raw_year}' in entry '{entry.key}'.",
                        file=source,
                        line=year_line,
                        key=entry.key,
                        field_name="year",
                        suggestion="Use a 4-digit year (e.g. 2024).",
                    )
                )
            else:
                year_val = int(raw_year)
                if year_val < 1450 or year_val > current_year + 1:
                    findings.append(
                        Finding(
                            rule="BP006",
                            severity=Severity.WARNING,
                            message=f"Suspicious publication year '{raw_year}' in entry '{entry.key}' (expected 1450-{current_year + 1}).",
                            file=source,
                            line=year_line,
                            key=entry.key,
                            field_name="year",
                        )
                    )
        else:
            raw_date = entry.get("date").strip()
            if raw_date:
                dm = _DATE_RE.match(raw_date)
                date_line = entry.field_lines.get("date", entry.line)
                if not dm:
                    findings.append(
                        Finding(
                            rule="BP006",
                            severity=Severity.WARNING,
                            message=f"Malformed date '{raw_date}' in entry '{entry.key}'.",
                            file=source,
                            line=date_line,
                            key=entry.key,
                            field_name="date",
                            suggestion="Use ISO date format YYYY, YYYY-MM, or YYYY-MM-DD.",
                        )
                    )
                else:
                    year_val = int(dm.group(1))
                    if year_val < 1450 or year_val > current_year + 1:
                        findings.append(
                            Finding(
                                rule="BP006",
                                severity=Severity.WARNING,
                                message=f"Suspicious publication year '{year_val}' in date '{raw_date}' of entry '{entry.key}'.",
                                file=source,
                                line=date_line,
                                key=entry.key,
                                field_name="date",
                            )
                        )

        raw_pages = entry.get("pages").strip()
        if raw_pages:
            pages_line = entry.field_lines.get("pages", entry.line)
            if not re.search(r"[0-9A-Za-z]", raw_pages):
                findings.append(
                    Finding(
                        rule="BP006",
                        severity=Severity.WARNING,
                        message=f"Malformed pages field '{raw_pages}' in entry '{entry.key}'.",
                        file=source,
                        line=pages_line,
                        key=entry.key,
                        field_name="pages",
                    )
                )
            else:
                range_match = _PURE_NUM_RANGE_RE.match(raw_pages)
                if range_match:
                    start_p = int(range_match.group(1))
                    end_p = int(range_match.group(2))
                    if end_p < start_p:
                        findings.append(
                            Finding(
                                rule="BP006",
                                severity=Severity.WARNING,
                                message=f"Reversed page range '{raw_pages}' in entry '{entry.key}'.",
                                file=source,
                                line=pages_line,
                                key=entry.key,
                                field_name="pages",
                                suggestion=f"Did you mean '{end_p}--{start_p}'?",
                            )
                        )
                    elif "--" not in raw_pages:
                        findings.append(
                            Finding(
                                rule="BP006",
                                severity=Severity.WARNING,
                                message=f"Page range '{raw_pages}' in entry '{entry.key}' does not use BibTeX '--'.",
                                file=source,
                                line=pages_line,
                                key=entry.key,
                                field_name="pages",
                                suggestion=f"Use '{normalize_pages(raw_pages)}'.",
                            )
                        )
                elif _SINGLE_HYPHEN_PAGES_RE.search(raw_pages) and "--" not in raw_pages:
                    findings.append(
                        Finding(
                            rule="BP006",
                            severity=Severity.WARNING,
                            message=f"Page range '{raw_pages}' in entry '{entry.key}' does not use BibTeX '--'.",
                            file=source,
                            line=pages_line,
                            key=entry.key,
                            field_name="pages",
                            suggestion=f"Use '{normalize_pages(raw_pages)}'.",
                        )
                    )

        # BP007: empty fields, placeholders, unprotected title caps
        for field_name, val in entry.fields.items():
            f_line = entry.field_lines.get(field_name, entry.line)
            if not val.strip():
                findings.append(
                    Finding(
                        rule="BP007",
                        severity=Severity.WARNING,
                        message=f"Empty field '{field_name}' in entry '{entry.key}'.",
                        file=source,
                        line=f_line,
                        key=entry.key,
                        field_name=field_name,
                        suggestion=f"Populate or remove the empty '{field_name}' field.",
                    )
                )
                continue
            pm = _PLACEHOLDER_RE.search(val)
            if pm:
                findings.append(
                    Finding(
                        rule="BP007",
                        severity=Severity.WARNING,
                        message=f"Placeholder marker '{pm.group(0)}' found in '{field_name}' of entry '{entry.key}'.",
                        file=source,
                        line=f_line,
                        key=entry.key,
                        field_name=field_name,
                        suggestion="Replace placeholder text with verified bibliographic data.",
                    )
                )

        title = entry.get("title")
        if title.strip():
            unprotected = _find_unprotected_caps(title)
            if unprotected:
                sample = ", ".join(unprotected[:5])
                findings.append(
                    Finding(
                        rule="BP007",
                        severity=Severity.WARNING,
                        message=f"Unprotected capitalization in title of '{entry.key}': {sample}.",
                        file=source,
                        line=entry.field_lines.get("title", entry.line),
                        key=entry.key,
                        field_name="title",
                        suggestion="Wrap acronyms and proper nouns in braces, e.g. {BERT}.",
                    )
                )

        norm_title = _normalize_text_for_fuzzy(title)
        first_author = extract_first_author_surname(entry.get("author"))
        year = entry.get("year").strip() or entry.get("date").strip()[:4]
        if norm_title:
            meta_records.append((entry, norm_title, first_author, year))

    # BP005: fuzzy duplicate titles/authors
    for i in range(len(meta_records)):
        e1, t1, a1, y1 = meta_records[i]
        for j in range(i + 1, len(meta_records)):
            e2, t2, a2, y2 = meta_records[j]
            if e1.key.lower() == e2.key.lower():
                continue
            sim = difflib.SequenceMatcher(None, t1, t2).ratio()
            same_author = bool(a1 and a2 and a1 == a2)
            same_year = bool(y1 and y2 and y1 == y2)
            if (
                (sim >= 0.85 and (same_author or same_year))
                or (sim >= 0.78 and same_author and same_year)
                or sim >= 0.94
            ):
                findings.append(
                    Finding(
                        rule="BP005",
                        severity=Severity.WARNING,
                        message=(
                            f"Possible duplicate work: '{e1.key}' (line {e1.line}) and "
                            f"'{e2.key}' (line {e2.line}) have {sim:.0%} title similarity."
                        ),
                        file=source,
                        line=e2.line,
                        key=e2.key,
                        field_name="title",
                        suggestion=f"Verify whether '{e2.key}' duplicates '{e1.key}'.",
                    )
                )

    # BP008: manuscript cross-check
    manuscript_paths = [str(m) for m in (manuscripts or [])]
    if manuscript_paths:
        cited_keys: set[str] = set()
        nocite_star = False
        for mp in manuscript_paths:
            m_keys, m_star = extract_manuscript_citations(mp)
            cited_keys.update(m_keys)
            nocite_star = nocite_star or m_star

        bib_keys_by_lower: dict[str, BibEntry] = {}
        for entry in doc.entries:
            bib_keys_by_lower.setdefault(entry.key.lower(), entry)

        cited_lower = {k.lower() for k in cited_keys}

        for ck in sorted(cited_keys):
            if ck.lower() not in bib_keys_by_lower:
                findings.append(
                    Finding(
                        rule="BP008",
                        severity=Severity.ERROR,
                        message=f"Undefined citation key '{ck}' referenced in manuscript.",
                        file=source,
                        line=1,
                        key=ck,
                        suggestion=f"Add an entry with key '{ck}' to '{source}'.",
                    )
                )

        if not nocite_star:
            for entry in doc.entries:
                if entry.key.lower() not in cited_lower:
                    findings.append(
                        Finding(
                            rule="BP008",
                            severity=Severity.WARNING,
                            message=f"Unused bibliography entry '{entry.key}' is not cited in manuscript.",
                            file=source,
                            line=entry.line,
                            key=entry.key,
                            suggestion=f"Cite '{entry.key}' or remove it from '{source}'.",
                        )
                    )

    return AuditReport(
        file=source,
        entry_count=len(doc.entries),
        findings=findings,
        manuscripts=manuscript_paths,
    )


def diff_documents(old_doc: BibDocument, new_doc: BibDocument) -> DiffResult:
    """Compute a structural field-level diff between two parsed :class:`BibDocument`s."""
    old_map: dict[str, BibEntry] = {e.key: e for e in old_doc.entries}
    new_map: dict[str, BibEntry] = {e.key: e for e in new_doc.entries}

    added = sorted(k for k in new_map if k not in old_map)
    removed = sorted(k for k in old_map if k not in new_map)
    modified: list[EntryDiff] = []
    unchanged = 0

    for key in sorted(k for k in old_map if k in new_map):
        oe = old_map[key]
        ne = new_map[key]
        changes: list[FieldChange] = []
        all_fields = sorted(set(oe.fields.keys()) | set(ne.fields.keys()))
        for fname in all_fields:
            ov = oe.fields.get(fname)
            nv = ne.fields.get(fname)
            if ov != nv:
                changes.append(FieldChange(field_name=fname, old_value=ov, new_value=nv))
        if oe.entry_type.lower() != ne.entry_type.lower() or changes:
            modified.append(
                EntryDiff(
                    key=key,
                    old_type=oe.entry_type,
                    new_type=ne.entry_type,
                    changes=changes,
                )
            )
        else:
            unchanged += 1

    return DiffResult(
        old_file=old_doc.source,
        new_file=new_doc.source,
        added=added,
        removed=removed,
        modified=modified,
        unchanged_count=unchanged,
    )


def audit_bibtex(text: str, source: str = "<string>") -> AuditReport:
    """Convenience wrapper to parse and audit raw BibTeX text."""
    return audit_document(parse_bibtex(text, source=source))
