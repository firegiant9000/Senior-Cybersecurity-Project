# Scan exceptions

Findings from security scanners that are knowingly left unfixed. Every entry has an expiry, and CI fails when an entry is expired or its window is too long.

## Policy

- Upgrade first. An exception is only for a finding with no fixed version, or a fix that is a breaking major upgrade needing its own work.
- The maximum window is 90 days (`Expires` minus `Added`). Exactly 90 days is allowed.
- Renewing means a new `Added` date and a fresh justification. Extending `Expires` alone is not a renewal.
- An entry is valid through its `Expires` date and fails the day after.
- `pip-audit`, `trivy`, `semgrep` and `zap` entries are suppressed in CI from this list (`python .github/scripts/scan_exceptions.py ids <scanner>`).
- `npm-audit`, `govulncheck` and `codeql` entries are recorded here but suppressed by other means: npm `overrides`, or a CodeQL dismissal whose comment cites the entry ID.
- A false positive or an intentional pattern is not an exception: dismiss the alert with a comment that names the control and the test. Exceptions are for real findings left unfixed.
- Dates are `YYYY-MM-DD`. Scanner is one of `pip-audit`, `npm-audit`, `govulncheck`, `trivy`, `codeql`, `semgrep`, `alembic-check`, `zap` (the ID is the ZAP plugin id, for example `10038`).
- The `## Exceptions` section holds only the table (no code blocks, nothing after the table), and the checker rejects anything else.
- Do not put secrets or personal data in this file.

## Exceptions

| ID | Scanner | Package / location | Reason | Compensating control | Added | Expires |
| --- | --- | --- | --- | --- | --- | --- |
| CVE-2026-137940 | pip-audit | pillow 13.0.0 (backend/requirements.txt, transitive via pdfplumber) | Integer overflow in ImageMath (GHSA-rr9w-vmjp-9cg9); pip-audit lists no fixed version | Nothing in backend/app imports PIL or pdfplumber; the only user is the manual script backend/scripts/ingest_ic3_enhanced.py, which parses the FBI IC3 report and never calls ImageMath. Upgrade when a fixed version is published | 2026-12-22 | 2027-01-21 |
