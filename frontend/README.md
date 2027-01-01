# MERIDIAN research workspace

[API reference](../docs/API.md) · [Generated contract](../docs/openapi.json) · [Render deployment](../docs/RENDER.md)

The web app reads the existing local FastAPI service. It contains no economic dataset, Python models, secrets, training routes or synthetic fallback values. The private warehouse and indexed artifacts are required for populated screens. The browser talks to a restricted same-origin Next.js route at `/research/...`. That route forwards only known v1 resources to the configured loopback origin. It drops browser cookies and authorization headers. Scenario requests accept same-origin JSON only. No general-purpose proxy, file upload or remote host is supported.

## Launch on Windows

Use the project root in the first PowerShell window. If the warehouse and service registry already exist, start the backend directly. Otherwise follow the [backend instructions](../docs/API.md) to prepare trusted local data first.

```powershell
.\.venv\Scripts\python.exe -m meridian.service serve --port 8765
```

From the repository root in the second window, use a Node installation with npm. The project was tested with Node 26.13.1 and npm 11.20.0. Install exact dependencies from the lockfile.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run build
npm.cmd start
```

Open [MERIDIAN](http://127.0.0.1:3140). The frontend binds IPv4 loopback on port 3140. For interactive local development use `npm.cmd run dev` instead of build and start. Stop the active server before rebuilding. Use Ctrl+C to stop each process. The only optional setting is `MERIDIAN_API_URL` in `frontend/.env.local`. It defaults to `http://127.0.0.1:8765`. The key is server-only. Do not copy the root credentials into this folder.

The [landing page](http://127.0.0.1:3140/) links to the [dashboard](http://127.0.0.1:3140/dashboard), each tool and both economy profiles. It requests the four latest-reading series over a bounded three-year window. The illustrations are local WebP assets. The navigation and methods remain available if the API goes offline.

When updating an existing local installation, rerun `.\scripts\setup.ps1` from the repository root for the pinned PDF libraries. The PDF illustrations and chart drawing run locally.

## Perspectives

Open [Perspectives](http://127.0.0.1:3140/dashboard?view=perspectives) and select an economy. Switch between household budgets, industry, per-person output and debt. The two scenarios use reversible slider settings. Each economy retains its own choices until a refresh. Export PDF uses those settings and includes both analytical comparisons. The illustrated outcomes use explicit assumptions and cannot identify causal effects.

## Appearance

Choose **Light** or **Dark** in the top bar. On small screens the same controls use sun and moon icons. The initial palette follows your device. Your choice is stored in this browser for this local origin and synchronizes across open tabs. The choice lasts for the current page only if local storage is unavailable.

## Verify

From `frontend/` with both services running, use these commands.

```powershell
npm.cmd run typecheck
npm.cmd test
npm.cmd run test:browser
```

The browser suite uses Playwright Core with an installed copy of Chrome. To test Edge instead, set `$env:MERIDIAN_TEST_BROWSER = "msedge"`. It checks the landing page and both themes on every screen at 1366 × 768 and 390 × 844 with the real service. It checks theme persistence, chart colors, filters and zoom, submits the same approved scenario per layout and saves private screenshots to the ignored `test-results/` folder. The availability, matched samples and release dates are assertions against the reviewed snapshot. If a new data release changes them, reconcile the assertions to the new evidence.

Run `npm.cmd run schema` to refresh `src/lib/schema.ts` from a newly reviewed OpenAPI schema. Check the typed endpoint mapping and runtime checks in `src/lib/api.ts` before accepting a schema change. The client propagates cancellation, rejects bad envelopes, loads bounded pages and caches successful GET responses in memory for up to 60 seconds. Status and simulations bypass that cache. An inconsistent snapshot interrupts the query. Reload snapshot clears browser memory and reads the active generation without triggering a source refresh.

## Current integration limits

- Browser views are query-addressable, for example `/dashboard?view=explorer&country=IND` and `/dashboard?view=models`. Legacy `/?view=...` links redirect to the dashboard. A page refresh restores the page and economy. Most chart and form settings are transient.
- Cross-country comparisons use approved WDI annual labels or historical IMF fiscal series. They are split by comparability key, with no ranking. A backend-approved base-100 resource would need aligned dates, per-series base values and comparability checks. Reindexing remains absent from this UI.
- Annual WEO growth is a separate provider table in Country Explorer. It does not overlay quarterly GDP or monthly projections. The monthly chart draws only issued target months and their intervals. Full continuous fans would require more issued horizons. The nowcast view uses only indexed target quarters.
- The supported indicator list comes from the API. Only the US GDP nowcast and scenario fit are available. Scenario Studio offers the effective federal funds rate and year-over-year payroll growth. New economies or shock variables need a reviewed implementation and corresponding API bounds. Growth and inflation regime labels are statistical. Mixture probabilities were withheld by the backend.
- US CPI lacks the recent uninterrupted history for forecast issuance. The inflation screen offers the latest 24 reference months for US accounting checks. India uses monthly MoSPI division history with separate January and November 2026 release detail. A period-discovery endpoint would be needed to discover new reviewed division snapshots automatically. No contributions are inferred.
- The session displays source review thresholds and observation frequencies. A provider publication calendar or exact next-release dates would require separate verified fields. The dated revision selector is limited to reviewed ALFRED GDP and payroll records.
- Use **Export PDF** in the top bar. Choose United States, India or both. The brief follows a standard series selection for the entire snapshot, independent of the currently zoomed chart. Run a US scenario before export to optionally include that experiment until you reload. Reopen an old report by its downloaded file. No server-side report storage or external upload is used.
- The local launcher binds both services to loopback. The Render guide keeps the API on a private network. Use the public frontend with data approved for sharing.
