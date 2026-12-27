# Contributing to bibplumb

Thank you for your interest in contributing to `bibplumb`!

## Development Setup

```bash
git clone https://github.com/mohiuddin-khan-shiam/bibplumb.git
cd bibplumb
uv sync --extra dev
```

## Quality Gates

Before opening a pull request, run the full local check suite:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run bibplumb check examples/sample_clean.bib
uv run bibplumb format --check examples/sample_clean.bib
```

## Design Constraints

- **Zero runtime dependencies:** Do not add third-party packages to `[project].dependencies`. All core functionality must use the Python 3.10+ standard library.
- **Offline tests:** Unit tests must run without internet access. Mock HTTP transport via `ScholarlyVerifier(transport=...)`.
- **Idempotency:** Any change to the parser or formatter must preserve `format(format(doc)) == format(doc)`.
- **No fabricated verification:** Network errors must always resolve to `VerificationStatus.UNVERIFIED`.

## Pull Request Process

1. Create a branch describing your change (`feat/...`, `fix/...`, `docs/...`).
2. Add or update unit tests covering your change.
3. Ensure all CI checks pass.
4. Keep commits focused and clear (Conventional Commits recommended).
