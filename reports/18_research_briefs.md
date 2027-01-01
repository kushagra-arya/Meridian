# Research briefs and chart reading

The current dashboard opens at [Meridian](http://127.0.0.1:3140/dashboard). Choose **Export PDF** in the header for a United States, India or combined research brief. The download icon serves the same purpose on phones. Run a US scenario before exporting to include it. You can deselect the scenario in the export dialog. Reports use standard windows from the pinned edition, independently of chart zoom or the selected history range.

The brief follows growth and household costs through structural changes, forecasts, public finances, IMF outlooks, matched model tests and sources. The joint edition opens with the latest shared WDI observations. Forecast points remain separate from actuals. Where a scenario is included the report records the specification and the result computed against the same model registry. The service rejects mixed snapshots. The browser exposes PDF only. The direct FastAPI metadata CSV endpoints remain for backward compatibility.

## Local review

The 27 December 2026 snapshot produced a 9-page India brief, a 20-page combined brief and a 13-page US example with a sustained 0.5 percentage-point rate increase for four quarters. That experiment is hypothetical. The report without the scenario is one page shorter. All three files were downloaded in Chrome, reopened with pypdf and rendered with PDFium for visual review. The personal research copies in `output/pdf` are ignored by Git. Check provider terms before sharing.

The five-year fixed-budget view uses the national headline CPI series. At November 2026 prices the purchasing power of 100 corresponded to 82.71 US dollars or 79.51 Indian rupees at each country's November 2021 prices. The US price index gap remains open. The US regime history includes 19 observed transitions out of an inflationary slowdown, 10 of which kept that label. No new model was fitted.

## Reproduce

Use the native [setup and startup instructions](../README.md). With the research app running, execute the following commands from the repository root.

```powershell
ruff check src tests scripts
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe scripts/check_api.py
Set-Location frontend
npm.cmd run lint
npm.cmd run typecheck
npm.cmd test
npm.cmd run test:failures
npm.cmd run test:browser
```

The Python suite passed 192 tests, and the local API check exercised 28 operations. The frontend passed 34 unit tests and eight integration edge cases. The production launcher compiled Next.js and verified the snapshot. No data was published, uploaded or newly collected.
