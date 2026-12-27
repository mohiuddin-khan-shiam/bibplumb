# Project Identity

- **Project Name:** `bibplumb`
- **Repository:** https://github.com/mohiuddin-khan-shiam/bibplumb
- **Tagline:** Offline-first BibTeX/BibLaTeX citation integrity auditor, canonical formatter, and live Crossref/OpenAlex/arXiv verifier.
- **Maintainer / Author:** S. M. Mohiuddin Khan Shiam
- **License:** MIT (`2026 S. M. Mohiuddin Khan Shiam`)
- **Initial Version:** `0.1.0`
- **Runtime:** Python 3.10+ (zero mandatory third-party runtime dependencies)
- **Build System:** `hatchling` (`src/bibplumb/` layout)
- **Dev Dependencies:** `pytest>=8.0.0`, `ruff>=0.4.0`, `mypy>=1.10.0`
- **Design Principles:**
  1. **Zero runtime dependency bloat** — relies exclusively on Python's standard library.
  2. **Offline-first & deterministic** — parsing, formatting, structural checks, and manuscript cross-checks never require internet access.
  3. **Zero fabrication** — live verification marks unreachable or failed lookups as `unverified` rather than inventing verification outcomes.
  4. **Strict idempotency** — re-running `bibplumb format` produces byte-identical output.
  5. **CI-ready** — emits terminal, JSON, Markdown, and SARIF 2.1.0 outputs with predictable exit codes.
