# Changelog

All notable changes to `bibplumb` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-27

### Added

- Resilient, zero-dependency BibTeX/BibLaTeX parser (`src/bibplumb/parser.py`) supporting nested braces, quoted strings, `@string` macros and `#` concatenation, `@preamble`, `@comment`, escaped characters, trailing commas, line tracking, and malformed-entry recovery.
- Strictly idempotent canonical formatter with optional key sorting, standardized field ordering, lowercase types/fields, 2-space indentation, DOI prefix stripping, and `--` page-range normalization.
- Offline structural and quality audit rules (`BP000`–`BP008`) including `.tex` and `.md` manuscript cross-checking (`--manuscript`).
- Live scholarly verifier (`src/bibplumb/verifier.py`) for Crossref, OpenAlex, and arXiv with injectable HTTP transport, polite `User-Agent`, rate-limit delay, optional JSON cache, metadata mismatch scoring, and retraction detection.
- Output reporters for Terminal, JSON, Markdown, SARIF 2.1.0, and structural BibTeX diff.
- CLI commands: `check`, `verify`, `format`, `diff`, `rules`, and `--version`.
- Realistic example files (`examples/sample_clean.bib`, `examples/sample_issues.bib`, `examples/sample_paper.tex`).
- GitHub Actions CI and scheduled weekly maintenance workflows.
