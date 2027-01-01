# MERIDIAN development rules

- Work data-first. Never fabricate observations, weights, dates, test outcomes or access.
- Verify APIs with official documentation and bounded real requests. Respect provider terms, rate limits and authentication.
- Preserve provider identifiers, version, observation period, release and vintage evidence, units, calendar and retrieval provenance. Keep unknowns explicit.
- Keep setup native to Windows and portable Python. No Docker, containers, orchestration or WSL dependency.
- Never expose secrets in code, output, URLs in logs, evidence or Git. Use local environment settings.
- Preserve backwards compatibility and existing user files. Keep architecture small and justified by current needs.
- Run tests and check evidence against the catalogue before handoff. Report failures explicitly.
- Stop at the requested phase. No bulk collection, modelling, forecasting, interface or deployment without separate user instruction and catalogue approval.
