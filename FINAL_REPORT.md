# Final Report — `bibplumb` v0.1.0

**Date:** 2026-12-27  
**Repository:** https://github.com/mohiuddin-khan-shiam/bibplumb  
**License:** MIT (`2026 S. M. Mohiuddin Khan Shiam`)  
**Location:** `d:\Projects\Github\bibplumb`

## Summary of Delivered Features

1. **Zero-Dependency Runtime Package (`src/bibplumb/`):**
   - `models.py` — Typed dataclasses for documents, entries, parse issues, audit findings, diffs, and verification reports.
   - `rules.py` — Rule registry covering `BP000`–`BP008`.
   - `parser.py` — Resilient BibTeX/BibLaTeX parser (`@string` macros & `#` concatenation, `@preamble`, `@comment`, nested braces, quoted strings, escaped characters, trailing commas, line tracking, unclosed-brace recovery) and strictly idempotent canonical formatter (lowercase types/fields, standardized field ordering, 2-space indentation, bare DOI normalization, `--` page-range normalization, optional `--sort-keys`).
   - `checks.py` — Offline structural and quality checks (`BP000`–`BP008`), `.tex`/`.md` manuscript citation cross-checker, and structural field-level diff engine.
   - `verifier.py` — Live scholarly verifier for Crossref, OpenAlex, and arXiv using only stdlib `urllib` and `xml.etree.ElementTree`, with injectable HTTP transport, polite `User-Agent`, timeout, rate-limit delay, optional JSON cache (never caches network failures), title/year/first-author checks, Crossref/OpenAlex retraction detection, and honest `unverified` fallback on network errors.
   - `reporters.py` — Terminal, JSON, Markdown (GitHub Actions summary), SARIF 2.1.0, and BibTeX diff reporters.
   - `cli.py` & `__main__.py` — CLI entry points: `check`, `verify`, `format`, `diff`, `rules`, and `--version`.
2. **Examples (`examples/`):**
   - `sample_clean.bib` — 5 classic CS papers (Srivastava et al. 2014, Kingma & Ba 2015, He et al. 2016, Vaswani et al. 2017, Devlin et al. 2019), canonically formatted with verified DOIs/arXiv IDs/page ranges.
   - `sample_issues.bib` — Realistic bibliography containing intentional `BP001`–`BP007` defects.
   - `sample_paper.tex` — LaTeX manuscript citing all 5 entries in `sample_clean.bib` plus a commented-out citation.
3. **Repository & CI Assets:**
   - Documentation & community files: `PROJECT_IDENTITY.md`, `README.md`, `FINAL_REPORT.md`, `LICENSE`, `.gitignore`, `.editorconfig`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`, `ROADMAP.md`, `CITATION.cff`, `assets/logo.svg`.
   - GitHub config: `.github/ISSUE_TEMPLATE/{bug_report.yml,feature_request.yml,config.yml}`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/dependabot.yml`.
   - Workflows: `.github/workflows/ci.yml` and `.github/workflows/maintenance.yml` (weekly cron `23 6 * * 4`, offline checks, doc link check, non-fatal public endpoint health check, step summary, zero fake commits).

## Exact Verification Results

Environment: Windows, Python `3.12.13`, `uv 0.11.25` (synced offline via `uv sync --extra dev --offline` after sandboxed PyPI access returned HTTP 403 and unsandboxed permission prompt timed out).

### Quality Checks

| Command | Result |
| :--- | :--- |
| `uv run --no-sync pytest -v` | `31 passed in 0.49s` (`test_checks.py`: 10, `test_cli.py`: 7, `test_parser.py`: 7, `test_reporters.py`: 2, `test_verifier.py`: 5) |
| `uv run --no-sync ruff check .` | `All checks passed!` |
| `uv run --no-sync ruff format --check .` | `22 files already formatted` |
| `uv run --no-sync mypy src` | `Success: no issues found in 9 source files` |

### CLI Verification Against `examples/`

| Command | Exit Code | Key Output |
| :--- | :---: | :--- |
| `bibplumb --version` | `0` | `bibplumb 0.1.0` |
| `bibplumb rules` | `0` | Lists `BP000` through `BP008` |
| `bibplumb check examples/sample_clean.bib --manuscript examples/sample_paper.tex --fail-on warn` | `0` | `bibplumb audit: examples\sample_clean.bib (5 entries)` / `PASS: No issues found.` |
| `bibplumb format --check examples/sample_clean.bib` | `0` | Already canonically formatted |
| `bibplumb check examples/sample_issues.bib` | `1` | `Summary: 6 error(s), 7 warning(s), 0 info (13 total)` (`BP001`, `BP002`, `BP003` DOI+arXiv, `BP004`, `BP005`, `BP006` year+pages, `BP007` TODO+empty+caps) |
| `bibplumb check examples/sample_issues.bib --format markdown` | `1` | Valid Markdown summary table with 13 findings |
| `bibplumb check examples/sample_issues.bib --format json` | `1` | `{'total': 13, 'errors': 6, 'warnings': 7, 'info': 0}` |
| `bibplumb check examples/sample_issues.bib --format sarif` | `1` | SARIF `2.1.0`, `13` results |
| `bibplumb diff examples/sample_clean.bib examples/sample_issues.bib` | `0` | `Added: 4, Removed: 3, Modified: 1, Unchanged: 1` |
| `bibplumb diff examples/sample_clean.bib examples/sample_issues.bib --format json` | `0` | `{'added': 4, 'removed': 3, 'modified': 1, 'unchanged': 1}` |
| `bibplumb format examples/sample_issues.bib --sort-keys` | `0` | Emitted 1596-byte canonically formatted BibTeX (idempotency verified in `test_cli.py` and `test_parser.py`) |

## Notes

- Live network tests against `api.crossref.org`, `api.openalex.org`, and `export.arxiv.org` were not executed from the offline sandbox; all verification paths (Crossref verified/retracted/cache, OpenAlex title search/retraction, arXiv verified/mismatch, and offline `UNVERIFIED` fallback) are tested offline via injectable `HttpTransport` in `tests/test_verifier.py`.
- No push to GitHub was performed.
