# Roadmap

Planned improvements for future releases of `bibplumb` (while preserving zero mandatory runtime dependencies):

## v0.2.0

- Inline configuration support via `pyproject.toml` (`[tool.bibplumb]`) and `.bibplumb.toml` for rule ignores and severity overrides.
- Per-entry suppression comments (e.g., `% bibplumb: ignore=BP007`).
- BibLaTeX `@dataset` and `@software` field-level hints and `crossref` inheritance resolution.

## v0.3.0

- Automatic safe `--fix` mode for deterministic issues (DOI prefix stripping, page-range `--`, empty-field pruning).
- Batch verification concurrency option (bounded thread pool using stdlib `concurrent.futures`).
- Pre-commit hook metadata (`.pre-commit-hooks.yaml`).
