<p align="center">
  <img src="assets/logo.svg" alt="bibplumb logo" width="96" height="96">
</p>

<h1 align="center">bibplumb</h1>

<p align="center">
  <strong>Offline-first BibTeX/BibLaTeX citation integrity auditor, canonical formatter, and live Crossref/OpenAlex/arXiv verifier.</strong>
</p>

<p align="center">
  <a href="https://github.com/mohiuddin-khan-shiam/bibplumb/actions/workflows/ci.yml"><img src="https://github.com/mohiuddin-khan-shiam/bibplumb/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/mohiuddin-khan-shiam/bibplumb/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB.svg" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/runtime%20deps-0%20(stdlib)-22c55e.svg" alt="Zero runtime dependencies">
</p>

---

`bibplumb` keeps academic bibliographies structurally sound, canonically formatted, synchronized with your manuscript source, and honestly checked against scholarly registries — with **zero third-party runtime dependencies**.

## Key Features

- **Resilient BibTeX/BibLaTeX Parser & Canonical Formatter**
  - Handles nested `{braces}`, `"quoted values"`, bare numeric/macro values, `@string` macros and `#` concatenation, `@preamble`, `@comment`, escaped characters, trailing commas, and exact line-number tracking.
  - Recovers gracefully from malformed entries and emits structured `BP000` diagnostics without crashing.
  - Canonical formatter enforces lowercase entry types/field names, standardized field order, 2-space indentation, bare DOI normalization (stripping `https://doi.org/` / `doi:`), and `--` page-range normalization. Strictly idempotent (`format(format(x)) == format(x)`).
- **Offline Structural & Quality Auditor (`BP001`–`BP008`)**
  - Duplicate keys, missing required fields, malformed DOIs/arXiv IDs, duplicate DOIs, fuzzy duplicate detection, suspicious years/page ranges, unprotected title capitalization / empty fields / placeholder markers (`TODO`, `TBD`, `FIXME`, `XXXX`), and `.tex` / `.md` manuscript cross-checking.
- **Live Scholarly Verifier (`Crossref`, `OpenAlex`, `arXiv`)**
  - Uses only Python stdlib `urllib` and `xml.etree.ElementTree` with polite `User-Agent`, configurable timeout, rate-limit delay, and optional JSON caching.
  - Checks title similarity (`difflib.SequenceMatcher`), publication year match, first-author surname match, and Crossref `update-to`/`updated-by`/`relation` + OpenAlex `is_retracted` retraction flags.
  - Network or offline failures are honestly reported as `unverified` (never fabricated and never cached).
- **CI-Ready Reporters**
  - Outputs **Terminal**, **JSON**, **Markdown** (for GitHub Actions step summaries), **SARIF 2.1.0**, and structural **BibTeX Diff** reports.

## Installation

Requires Python 3.10+.

```bash
# Editable install from source with uv
uv sync --extra dev

# Or install with pip
pip install -e .
```

## Quick Start

```bash
# Run offline audit checks
bibplumb check examples/sample_clean.bib

# Cross-check bibliography against LaTeX/Markdown manuscripts
bibplumb check examples/sample_clean.bib --manuscript examples/sample_paper.tex --fail-on warn

# Export SARIF 2.1.0 or Markdown report
bibplumb check examples/sample_issues.bib --format sarif --out report.sarif
bibplumb check examples/sample_issues.bib --format markdown

# Check or apply canonical formatting (with optional key sorting)
bibplumb format examples/sample_clean.bib --check
bibplumb format refs.bib --write --sort-keys

# Verify entries live against Crossref, OpenAlex, and arXiv
bibplumb verify refs.bib --cache .bibplumb_cache.json --mailto you@example.edu

# Compare two bibliography files structurally
bibplumb diff old.bib new.bib --format markdown

# List all built-in audit rules
bibplumb rules
```

## Built-in Rules

| Code | Severity | Name | Description |
| :--- | :--- | :--- | :--- |
| `BP000` | error | `parse-error` | Malformed BibTeX/BibLaTeX syntax encountered during parsing. |
| `BP001` | error | `duplicate-key` | Duplicate citation keys (case-insensitive). |
| `BP002` | error | `missing-required-field` | Missing required fields for the entry type. |
| `BP003` | error | `invalid-identifier` | Malformed DOI syntax or invalid arXiv ID format. |
| `BP004` | error | `duplicate-doi` | Multiple distinct entries share the same normalized DOI. |
| `BP005` | warning | `fuzzy-duplicate` | Possible double-cited work detected by title/author/year similarity. |
| `BP006` | warning | `invalid-year-or-pages` | Suspicious/non-numeric year or malformed/reversed page range. |
| `BP007` | warning | `title-or-placeholder-quality` | Unprotected title capitalization, empty fields, or placeholders (`TODO`, `TBD`, `FIXME`, `XXXX`). |
| `BP008` | error / warning | `manuscript-xref` | Undefined manuscript citations (error) or unused bibliography entries (warning). |

## Exit Codes

| Command | `0` | `1` | `2` |
| :--- | :--- | :--- | :--- |
| `check` | No failing findings | Errors found (or warnings with `--fail-on warn`) | Input file missing |
| `verify` | All entries `verified` or `unverified` | Any `retracted`, `mismatch`, or `not_found` | Input file missing |
| `format --check` | Already canonically formatted | Formatting changes required | Input file missing |
| `diff` | Diff generated | — | Input file missing |

## Development

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

## Citation

If `bibplumb` helps keep your research bibliography accurate, see [`CITATION.cff`](CITATION.cff) or cite:

> S. M. Mohiuddin Khan Shiam. *bibplumb: Offline-first BibTeX/BibLaTeX citation integrity auditor, canonical formatter, and live Crossref/OpenAlex/arXiv verifier.* MIT License, 2026. https://github.com/mohiuddin-khan-shiam/bibplumb

## License

[MIT](LICENSE) © 2026 S. M. Mohiuddin Khan Shiam
