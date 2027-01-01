# Security Policy

## Supported Versions

Security fixes are provided for the latest released minor version of **PaperLens**:

| Version | Supported |
|---|---|
| `0.5.x` | Yes |
| `< 0.5.0` | Please upgrade to the latest release |

---

## Security Scope & Threat Model

PaperLens is designed as a **local-first, offline** scientific tool, but users frequently process untrusted third-party inputs. We take security issues in the following areas seriously:

1. **HTML Dashboard XSS / Script Injection (`src/paperlens/dashboard.py`)**:
   - Paper titles, abstracts, author names, journal strings, or rationales from external APIs/BibTeX/PDFs are embedded into standalone HTML reports. All dynamic data rendered into DOM or inline `<script>` JSON payloads must be strictly escaped (`</script>`-safe JSON escaping and HTML entity escaping).
2. **Untrusted Local PDF Parsing (`src/paperlens/ingest.py --pdf-dir`)**:
   - Parsing maliciously crafted PDFs via optional `pypdf` could trigger parser crashes, excessive memory consumption, or malformed metadata strings. Always keep `pypdf` up to date and report any path traversal or unsafe file-writing issues immediately.
3. **SQL Injection & Database Safety**:
   - All SQLite queries and FTS5 inputs must use parameterized queries and sanitized FTS query syntax.
4. **Outbound Network Requests**:
   - PaperLens makes outbound HTTP requests **only** when explicitly invoked via `ingest --openalex`, `ingest --crossref`, or `ingest --pdf-dir --crossref-enrich`. No telemetry or background network calls exist.

---

## Reporting a Vulnerability

Please **do not** open a public GitHub Issue for security vulnerabilities.

Instead, please report them privately via:
- **GitHub Security Advisories**: https://github.com/YuanYuan613/paperlens/security/advisories/new

Include:
- A clear description of the vulnerability and potential impact;
- Minimal reproduction steps (or sanitized sample input);
- Affected PaperLens version, Python version, and OS.

We aim to acknowledge reports within **72 hours** and release a coordinated fix promptly.
