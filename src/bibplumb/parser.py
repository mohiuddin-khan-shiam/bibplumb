"""Resilient BibTeX/BibLaTeX parser and strictly idempotent canonical formatter."""

from __future__ import annotations

import re
from pathlib import Path

from bibplumb.models import BibDocument, BibEntry, ParseIssue, Severity

# Standard BibTeX month macros (kept bare in canonical output when used bare).
STANDARD_MONTH_MACROS: frozenset[str] = frozenset(
    {"jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"}
)

CANONICAL_FIELD_ORDER: tuple[str, ...] = (
    "author",
    "editor",
    "title",
    "booktitle",
    "journal",
    "series",
    "volume",
    "number",
    "pages",
    "publisher",
    "address",
    "organization",
    "institution",
    "school",
    "edition",
    "chapter",
    "year",
    "month",
    "doi",
    "eprint",
    "archiveprefix",
    "primaryclass",
    "url",
    "isbn",
    "issn",
    "note",
    "abstract",
    "keywords",
)

_FIELD_ORDER_INDEX: dict[str, int] = {name: i for i, name in enumerate(CANONICAL_FIELD_ORDER)}

_DOI_PREFIX_RE = re.compile(
    r"^\s*(?:https?://(?:dx\.)?doi\.org/|doi:\s*)+",
    re.IGNORECASE,
)

# Matches page range separators like "12-15", "12 - 15", "12--15", "12---15", "e1-e5"
_PAGE_RANGE_RE = re.compile(r"(?<=[0-9A-Za-z])\s*(?:[\u2013\u2014]|-{1,3})\s*(?=[0-9A-Za-z])")

_WHITESPACE_RE = re.compile(r"\s+")

_IDENT_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.:/+")
_KEY_STOP_CHARS = frozenset(", \t\r\n})=")


def normalize_doi(raw: str) -> str:
    """Strip common URL/scheme prefixes and surrounding whitespace from a DOI."""
    cleaned = raw.strip()
    if cleaned.startswith("{") and cleaned.endswith("}"):
        cleaned = cleaned[1:-1].strip()
    cleaned = _DOI_PREFIX_RE.sub("", cleaned)
    return cleaned.strip()


def normalize_pages(raw: str) -> str:
    """Normalize page range separators to BibTeX double-hyphen (``--``)."""
    cleaned = collapse_whitespace(raw)
    if not cleaned:
        return ""
    # Split on commas or semicolons so multi-part page specs normalize cleanly.
    parts = re.split(r"(\s*[,;]\s*)", cleaned)
    normalized_parts: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            normalized_parts.append(part.strip() + " ")
        else:
            stripped = part.strip()
            normalized_parts.append(_PAGE_RANGE_RE.sub("--", stripped))
    return "".join(normalized_parts).strip()


def collapse_whitespace(value: str) -> str:
    """Collapse runs of whitespace (including newlines) into single spaces."""
    return _WHITESPACE_RE.sub(" ", value).strip()


def strip_outer_braces(value: str) -> str:
    """Strip one or more balanced outer brace pairs enclosing the full string."""
    s = value.strip()
    while len(s) >= 2 and s[0] == "{" and s[-1] == "}":
        depth = 0
        encloses_all = True
        escaped = False
        for i, ch in enumerate(s):
            if escaped:
                escaped = False
                continue
            if ch == "\\":
                escaped = True
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0 and i < len(s) - 1:
                    encloses_all = False
                    break
        if encloses_all and depth == 0:
            s = s[1:-1].strip()
        else:
            break
    return s


class _BibParser:
    """Single-pass resilient recursive-descent parser for BibTeX/BibLaTeX."""

    def __init__(self, text: str, source: str) -> None:
        self.text = text
        self.length = len(text)
        self.pos = 0
        self.line = 1
        self.col = 1
        self.source = source
        self.doc = BibDocument(source=source)

    def _eof(self) -> bool:
        return self.pos >= self.length

    def _peek(self, offset: int = 0) -> str:
        idx = self.pos + offset
        if idx >= self.length:
            return ""
        return self.text[idx]

    def _advance(self) -> str:
        ch = self.text[self.pos]
        self.pos += 1
        if ch == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def _add_issue(
        self,
        message: str,
        line: int | None = None,
        col: int | None = None,
        severity: Severity = Severity.ERROR,
    ) -> None:
        self.doc.issues.append(
            ParseIssue(
                line=self.line if line is None else line,
                column=self.col if col is None else col,
                message=message,
                severity=severity,
            )
        )

    def _skip_ws_and_line_comments(self) -> None:
        while not self._eof():
            ch = self._peek()
            if ch in " \t\r\n":
                self._advance()
            elif ch == "%":
                while not self._eof() and self._peek() != "\n":
                    self._advance()
            else:
                break

    def _set_pos(self, pos: int) -> None:
        self.pos = pos
        prefix = self.text[:pos]
        newlines = prefix.count("\n")
        self.line = newlines + 1
        last_nl = prefix.rfind("\n")
        self.col = (pos - last_nl) if last_nl >= 0 else (pos + 1)

    def _rewind_unclosed_to_next_entry(self, start: int) -> str:
        """If an unclosed value swallowed a subsequent ``@entry{``, rewind to it."""
        span = self.text[start : self.pos]
        match = re.search(r"(?:^|\n)[ \t]*@[A-Za-z]+\s*[{(]", span)
        if match is None:
            return span
        at_offset = span.find("@", match.start())
        new_pos = start + at_offset
        self._set_pos(new_pos)
        return span[:at_offset]

    def _read_braced(self, close_char: str = "}") -> tuple[str, bool]:
        """Read content inside ``{...}`` (opening delimiter already consumed).

        Returns ``(content, closed_ok)``.
        """
        start = self.pos
        depth = 1
        escaped = False
        while not self._eof():
            ch = self._advance()
            if escaped:
                escaped = False
                continue
            if ch == "\\":
                escaped = True
                continue
            if ch == "{" and close_char == "}":
                depth += 1
            elif ch == close_char:
                depth -= 1
                if depth == 0:
                    return self.text[start : self.pos - 1], True
        return self._rewind_unclosed_to_next_entry(start), False

    def _read_quoted(self) -> tuple[str, bool]:
        """Read content inside ``"..."`` (opening quote already consumed).

        Braces inside quotes suppress quote termination, per BibTeX rules.
        """
        start = self.pos
        brace_depth = 0
        escaped = False
        while not self._eof():
            ch = self._advance()
            if escaped:
                escaped = False
                continue
            if ch == "\\":
                escaped = True
                continue
            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                if brace_depth > 0:
                    brace_depth -= 1
            elif ch == '"' and brace_depth == 0:
                return self.text[start : self.pos - 1], True
        return self.text[start : self.pos], False

    def _read_identifier(self) -> str:
        start = self.pos
        while not self._eof() and self._peek() in _IDENT_CHARS:
            self._advance()
        return self.text[start : self.pos]

    def _read_value(self) -> tuple[str, str, bool]:
        """Parse a BibTeX value (possibly ``#``-concatenated).

        Returns ``(raw_value, resolved_value, is_bare_macro)``.
        """
        raw_parts: list[str] = []
        resolved_parts: list[str] = []
        parts_count = 0
        single_is_bare_macro = False

        while True:
            self._skip_ws_and_line_comments()
            if self._eof():
                self._add_issue("Unexpected end of file while reading field value.")
                break

            ch = self._peek()
            part_start_line = self.line
            part_start_col = self.col
            if ch == "{":
                self._advance()
                inner, ok = self._read_braced("}")
                if not ok:
                    self._add_issue(
                        "Unclosed '{' in field value.", line=part_start_line, col=part_start_col
                    )
                raw_parts.append(inner)
                resolved_parts.append(inner)
                parts_count += 1
            elif ch == '"':
                self._advance()
                inner, ok = self._read_quoted()
                if not ok:
                    self._add_issue(
                        "Unclosed '\"' in field value.", line=part_start_line, col=part_start_col
                    )
                raw_parts.append(inner)
                resolved_parts.append(inner)
                parts_count += 1
            else:
                ident = self._read_identifier()
                if not ident:
                    # Recover gracefully on unexpected punctuation.
                    bad = self._peek()
                    self._add_issue(
                        f"Unexpected character {bad!r} in field value.",
                        line=part_start_line,
                        col=part_start_col,
                    )
                    break
                raw_parts.append(ident)
                lower_ident = ident.lower()
                if lower_ident in self.doc.strings:
                    resolved_parts.append(self.doc.strings[lower_ident])
                    if parts_count == 0:
                        single_is_bare_macro = True
                elif lower_ident in STANDARD_MONTH_MACROS:
                    resolved_parts.append(lower_ident)
                    if parts_count == 0:
                        single_is_bare_macro = True
                else:
                    resolved_parts.append(ident)
                    if not ident.isdigit() and parts_count == 0:
                        single_is_bare_macro = True
                parts_count += 1

            self._skip_ws_and_line_comments()
            if not self._eof() and self._peek() == "#":
                self._advance()
                single_is_bare_macro = False
                continue
            break

        raw_joined = (
            " # ".join(raw_parts) if len(raw_parts) > 1 else (raw_parts[0] if raw_parts else "")
        )
        resolved_joined = "".join(resolved_parts)
        return raw_joined, resolved_joined, (parts_count == 1 and single_is_bare_macro)

    def _recover_to_next_at(self) -> None:
        while not self._eof() and self._peek() != "@":
            self._advance()

    def parse(self) -> BibDocument:
        while not self._eof():
            self._skip_ws_and_line_comments()
            if self._eof():
                break
            ch = self._peek()
            if ch != "@":
                # Free text outside entries is ignored in BibTeX (acts as comment).
                while not self._eof() and self._peek() != "@":
                    self._advance()
                continue

            entry_line = self.line
            entry_col = self.col
            self._advance()  # consume '@'
            self._skip_ws_and_line_comments()
            raw_type = self._read_identifier()
            if not raw_type:
                self._add_issue("Expected entry type after '@'.", line=entry_line, col=entry_col)
                self._recover_to_next_at()
                continue

            entry_type = raw_type.lower()
            self._skip_ws_and_line_comments()

            if entry_type == "comment":
                if not self._eof() and self._peek() in "{(":
                    open_ch = self._advance()
                    close_ch = "}" if open_ch == "{" else ")"
                    content, ok = self._read_braced(close_ch)
                    if not ok:
                        self._add_issue(
                            f"Unclosed '@comment{open_ch}'.", line=entry_line, col=entry_col
                        )
                    self.doc.comments.append(content)
                else:
                    start = self.pos
                    while not self._eof() and self._peek() != "\n":
                        self._advance()
                    self.doc.comments.append(self.text[start : self.pos].strip())
                continue

            if self._eof() or self._peek() not in "{(":
                self._add_issue(
                    f"Expected '{{' or '(' after '@{raw_type}'.",
                    line=entry_line,
                    col=entry_col,
                )
                self._recover_to_next_at()
                continue

            open_delim = self._advance()
            close_delim = "}" if open_delim == "{" else ")"

            if entry_type == "preamble":
                _, resolved, _ = self._read_value()
                self._skip_ws_and_line_comments()
                if not self._eof() and self._peek() == close_delim:
                    self._advance()
                else:
                    self._add_issue(
                        f"Expected '{close_delim}' to close @preamble.",
                        line=entry_line,
                        col=entry_col,
                    )
                self.doc.preambles.append(resolved)
                continue

            if entry_type == "string":
                self._skip_ws_and_line_comments()
                name = self._read_identifier()
                self._skip_ws_and_line_comments()
                if not name or self._eof() or self._peek() != "=":
                    self._add_issue(
                        "Malformed @string definition; expected 'name = value'.",
                        line=entry_line,
                        col=entry_col,
                    )
                    self._recover_to_next_at()
                    continue
                self._advance()  # consume '='
                _, resolved, _ = self._read_value()
                self._skip_ws_and_line_comments()
                if not self._eof() and self._peek() == close_delim:
                    self._advance()
                else:
                    self._add_issue(
                        f"Expected '{close_delim}' to close @string{{{name}}}.",
                        line=entry_line,
                        col=entry_col,
                    )
                self.doc.strings[name.lower()] = resolved
                continue

            # Regular bibliographic entry
            self._skip_ws_and_line_comments()
            key_start = self.pos
            while not self._eof() and self._peek() not in _KEY_STOP_CHARS:
                self._advance()
            key = self.text[key_start : self.pos].strip()
            if not key:
                self._add_issue(
                    f"Missing citation key in @{raw_type} entry.",
                    line=entry_line,
                    col=entry_col,
                )
                self._recover_to_next_at()
                continue

            self._skip_ws_and_line_comments()
            if not self._eof() and self._peek() == ",":
                self._advance()
            elif not self._eof() and self._peek() == close_delim:
                self._advance()
                self.doc.entries.append(
                    BibEntry(
                        entry_type=entry_type,
                        key=key,
                        fields={},
                        line=entry_line,
                        end_line=self.line,
                    )
                )
                continue
            else:
                self._add_issue(
                    f"Expected ',' after citation key '{key}' in @{raw_type}.",
                    line=self.line,
                    col=self.col,
                )
                self._recover_to_next_at()
                continue

            fields: dict[str, str] = {}
            raw_fields: dict[str, str] = {}
            field_lines: dict[str, int] = {}
            field_is_bare: set[str] = set()
            entry_closed = False

            while not self._eof():
                self._skip_ws_and_line_comments()
                if self._eof():
                    break
                if self._peek() == close_delim:
                    self._advance()
                    entry_closed = True
                    break
                if self._peek() == ",":
                    # Tolerate stray comma after trailing comma or empty slot.
                    self._advance()
                    continue

                f_line = self.line
                f_col = self.col
                raw_name = self._read_identifier()
                if not raw_name:
                    self._add_issue(
                        f"Expected field name in @{raw_type}{{{key}}}.",
                        line=f_line,
                        col=f_col,
                    )
                    # Skip to next comma or closing delimiter for recovery.
                    while not self._eof() and self._peek() not in f",{close_delim}@":
                        self._advance()
                    if not self._eof() and self._peek() == "@":
                        break
                    continue

                field_name = raw_name.lower()
                self._skip_ws_and_line_comments()
                if self._eof() or self._peek() != "=":
                    self._add_issue(
                        f"Expected '=' after field '{raw_name}' in @{raw_type}{{{key}}}.",
                        line=f_line,
                        col=f_col,
                    )
                    while not self._eof() and self._peek() not in f",{close_delim}@":
                        self._advance()
                    if not self._eof() and self._peek() == "@":
                        break
                    continue

                self._advance()  # consume '='
                raw_val, resolved_val, is_bare = self._read_value()

                if field_name in fields:
                    self._add_issue(
                        f"Duplicate field '{field_name}' in entry '{key}'.",
                        line=f_line,
                        col=f_col,
                        severity=Severity.WARNING,
                    )

                fields[field_name] = resolved_val
                raw_fields[field_name] = raw_val
                field_lines[field_name] = f_line
                if is_bare:
                    field_is_bare.add(field_name)

                self._skip_ws_and_line_comments()
                if not self._eof() and self._peek() == ",":
                    self._advance()
                elif not self._eof() and self._peek() == close_delim:
                    self._advance()
                    entry_closed = True
                    break
                elif not self._eof():
                    self._add_issue(
                        f"Expected ',' or '{close_delim}' after field '{raw_name}' in entry '{key}'.",
                        line=self.line,
                        col=self.col,
                    )
                    if self._peek() == "@":
                        break

            if not entry_closed:
                self._add_issue(
                    f"Unclosed @{raw_type}{{{key}}} entry (missing '{close_delim}').",
                    line=entry_line,
                    col=entry_col,
                )

            self.doc.entries.append(
                BibEntry(
                    entry_type=entry_type,
                    key=key,
                    fields=fields,
                    raw_fields=raw_fields,
                    field_lines=field_lines,
                    field_is_bare=field_is_bare,
                    line=entry_line,
                    end_line=self.line,
                )
            )

        return self.doc


def parse_bibtex(text: str, source: str = "<string>") -> BibDocument:
    """Parse BibTeX/BibLaTeX text into a :class:`BibDocument`."""
    return _BibParser(text, source=source).parse()


def parse_file(path: str | Path) -> BibDocument:
    """Read and parse a BibTeX/BibLaTeX file using UTF-8 (with BOM tolerance)."""
    p = Path(path)
    content = p.read_text(encoding="utf-8-sig")
    return parse_bibtex(content, source=str(p))


def _canonical_field_value(
    field_name: str,
    entry: BibEntry,
    known_strings: frozenset[str],
) -> tuple[str, bool]:
    """Return ``(formatted_value, keep_bare)`` for a single entry field."""
    raw = entry.raw_fields.get(field_name, entry.fields.get(field_name, ""))
    is_bare = field_name in entry.field_is_bare

    if is_bare:
        token = raw.strip()
        lower = token.lower()
        if lower in STANDARD_MONTH_MACROS or lower in known_strings:
            return lower, True
        if token.isdigit():
            return token, False

    value = collapse_whitespace(entry.fields.get(field_name, ""))
    if field_name == "doi":
        value = normalize_doi(value)
    elif field_name == "pages":
        value = normalize_pages(value)
    return value, False


def _ordered_fields(fields: dict[str, str]) -> list[str]:
    return sorted(
        fields.keys(),
        key=lambda name: (_FIELD_ORDER_INDEX.get(name, len(CANONICAL_FIELD_ORDER)), name),
    )


def format_document(doc: BibDocument, *, sort_keys: bool = False) -> str:
    """Serialize a :class:`BibDocument` in canonical, strictly idempotent form.

    Canonical rules:
    - Lowercase entry types and field names
    - Standardized field order (unknown fields sorted alphabetically afterward)
    - Consistent 2-space indentation and no trailing comma on final field
    - DOI prefix normalization (strips ``https://doi.org/`` / ``doi:``)
    - Page range normalization (``-``, ``\\u2013``, ``\\u2014`` -> ``--``)
    - Optional deterministic case-insensitive sorting by citation key
    - LF line endings and single trailing newline
    """
    blocks: list[str] = []

    for preamble in doc.preambles:
        cleaned = collapse_whitespace(preamble)
        blocks.append(f"@preamble{{{cleaned}}}")

    for name in sorted(doc.strings.keys()):
        val = collapse_whitespace(doc.strings[name])
        blocks.append(f"@string{{{name} = {{{val}}}}}")

    known_strings = frozenset(doc.strings.keys())
    entries = list(doc.entries)
    if sort_keys:
        entries.sort(key=lambda e: (e.key.lower(), e.key))

    for entry in entries:
        lines: list[str] = [f"@{entry.entry_type.lower()}{{{entry.key},"]
        ordered = _ordered_fields(entry.fields)
        for idx, field_name in enumerate(ordered):
            val, keep_bare = _canonical_field_value(field_name, entry, known_strings)
            comma = "," if idx < len(ordered) - 1 else ""
            if keep_bare:
                lines.append(f"  {field_name} = {val}{comma}")
            else:
                lines.append(f"  {field_name} = {{{val}}}{comma}")
        lines.append("}")
        blocks.append("\n".join(lines))

    if not blocks:
        return ""
    return "\n\n".join(blocks) + "\n"
