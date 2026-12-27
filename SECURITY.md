# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `0.1.x` | Yes |

## Reporting a Vulnerability

If you discover a security issue in `bibplumb` (for example, XML parsing hazards, path traversal in `--out`/`--cache`, or unsafe handling of remote API responses), please **do not** disclose it publicly in an issue.

Instead, report it via **GitHub Private Vulnerability Reporting** on the repository:
https://github.com/mohiuddin-khan-shiam/bibplumb/security/advisories/new

Include:

- Affected `bibplumb` version and Python version.
- Minimal reproduction input (e.g., crafted `.bib` file or mock API payload).
- Impact summary and suggested remediation if available.

## Security Design Notes

- Core runtime has zero third-party dependencies.
- `verify` uses HTTPS endpoints (`api.crossref.org`, `api.openalex.org`, `export.arxiv.org`) with explicit request timeouts.
- Verification caches store only normalized bibliographic metadata, never credentials.
