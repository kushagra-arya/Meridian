# MERIDIAN workspace and coverage review

The new [home page](http://127.0.0.1:3140/) opens the [dashboard](http://127.0.0.1:3140/dashboard) and individual research tools. The globe and city scenes are decorative illustrations stored locally. The landing page uses the same series IDs and reporting periods as Overview. It offers a retry when readings are unavailable.

## Active coverage

The reviewed local snapshot is `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd`, dated 27 December 2026. The CSV export contained 140 native and derived series definitions. Browser checks matched the four landing readings to the dashboard.

| Economy | Definitions | Real GDP growth vs year earlier | Consumer prices vs year earlier |
|---|---:|---|---|
| United States | 68 | 2.28% · Q3 2026 · BEA via FRED | 3.68% · Nov 2026 · BLS via FRED |
| India | 72 | 7.92% · FY2026–27 Q2 · MoSPI | 6.17% · Nov 2026 · MoSPI |

The two economies have quarterly GDP, monthly prices, activity indicators and research modules. The other eight were limited to narrower comparison or indicator coverage. [Product scope](../src/meridian/scope.py) controls active research queries, service filters, scheduled refresh selection, catalogue presentation and collection jobs. The archived audit, raw bundles and verified snapshots keep the original country set. Reproducing the earlier analytics validation explicitly uses archive mode.

The US-only navigation labels flag GDP nowcasting and scenarios. India has inflation break analysis but lacks sufficient quarterly observations for regime labels. Missing US price readings remain visible as gaps. Indian category rates are descriptive. No new model was trained or series interpolated.

## Verification

The shared chart component requires a short reading guide. The [explanations](../frontend/src/lib/stories.ts) keep rates, levels, missing readings and scenario differences distinct. The full-size dialog uses the same guide. Chart series, aggregation and model algorithms are unchanged.

Run these commands from the repository root. The production launcher stays in its own PowerShell window.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1 -Production
```

In a second PowerShell window run the checks.

```powershell
ruff check src tests scripts
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe scripts/check_api.py
.\.venv\Scripts\python.exe -m meridian refresh --dry-run
.\.venv\Scripts\python.exe -m meridian backfill --source wdi --dry-run
Set-Location frontend
npm.cmd run lint
npm.cmd run typecheck
npm.cmd test
npm.cmd run test:browser
npm.cmd run test:failures
```

Python passed 189 tests. The local API exercise covered all 26 operations on 25 paths. The production build, TypeScript checks and 33 frontend tests passed. Chrome exercised all ten screens and the landing page in both themes at 1366 and 390 pixels. Eight integration edge cases passed, including the offline landing page, retry, stale data and touch navigation. The refresh and WDI backfill previews made no external requests. These checks use the local snapshot and do not establish future source availability.
