# Local MERIDIAN workspace

## Start from PowerShell

From the repository root with Python 3.12, Node 22 or newer and a verified private archive, run the native foreground launcher.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open http://127.0.0.1:3140 after the launcher reports readiness. FastAPI uses port 8765. Press Ctrl+C in the launcher window to stop both services. The Windows job ties child processes to the foreground launcher, including processes spawned by Next.js. The launcher also stops the other service if either exits.

```powershell
# Verify local dependencies, data and model artifacts without starting services.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1 -Check

# Build and run production on another pair of local ports.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1 -ApiPort 8766 -WebPort 3141 -Production
```

The launcher uses a dedicated ignored Next.js build directory. It checks dependency consistency, verifies the archived snapshot and registry, and waits for a matching snapshot through FastAPI and the browser’s Next.js relay. It then checks the frontend document. The normal command runs Next.js in developer mode. The production option builds before serving. Each command uses the repository’s own Python environment and Node packages.

## Start each service separately

In PowerShell at the repository root, start the API.

```powershell
.\.venv\Scripts\python.exe -m meridian.service serve --port 8765
```

In a separate PowerShell window from the same root, start the frontend.

```powershell
Set-Location frontend
$env:MERIDIAN_API_URL = 'http://127.0.0.1:8765'
npm.cmd run dev
```

For the default frontend production build, substitute `npm.cmd run build` followed by `npm.cmd start`. Each window has its own Ctrl+C shutdown. The frontend URL and upstream setting must agree with the chosen ports. Both processes use loopback.

## Refresh and model publication

The scheduler command is the existing [native refresh entry point](REFRESH.md). The application startup process and refresh task have separate lifetimes, so refreshing does not depend on an open browser.

```powershell
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\scripts\refresh.ps1 --dry-run
```

The dry run prints a due-source plan with zero provider requests and zero application writes. A real refresh is a separate operator action using the same wrapper without the dry-run flag. Exit 0 includes unchanged data. Exit 1 denotes an isolated partial failure. Exit 2 denotes a held or rejected candidate. The Data Observatory shows the last refresh result and data freshness independently. See the [refresh guide](REFRESH.md) for provider cadence and manual inputs.

After a successful material change, verify the warehouse and review model eligibility before publishing a corresponding model registry. Existing models and issues remain pinned to their original data. The app serves dated eligible results and exposes stale or unavailable model states when a matching registry is missing. A registry update on the same warehouse snapshot also changes the service generation. Use **Reload snapshot** to read the latest generation. A foreground launcher does not register jobs in Windows Task Scheduler.

## Troubleshooting

| Symptom | Check |
|---|---|
| Missing Python interpreter or dependency conflict | Run `scripts/setup.ps1`, then rerun the launcher’s `-Check` option. |
| Missing Next.js or unmatched package versions | Run `npm.cmd ci` in `frontend`. |
| Port already in use | Use a different pair of ports or stop the existing MERIDIAN process from its terminal. |
| Snapshot or model preflight failed | Run `python -m meridian warehouse verify` in the environment. Inspect the active warehouse and registry before running `python -m meridian.service index`. |
| Browser says the data or model artifacts changed | Select **Reload snapshot**. Check the Data Observatory and the artifact cutoffs if results remain stale. |
| Scenario blocked or forecast withheld | Check the availability and bounds visible in the relevant research screen. Some countries, inputs and horizons are unsupported. |
| A new Windows process job could not be assigned | Use a regular local PowerShell window or start the two services separately. |

Local QA and the definition of demo-ready are recorded in the [end-to-end QA report](../reports/15_end_to_end_qa.md).
