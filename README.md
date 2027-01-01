# Meridian

Meridian is a macroeconomic research workspace for the United States and India. It pairs a Next.js dashboard with a versioned FastAPI service backed by a verified Parquet warehouse and DuckDB.

- Explore economic indicators, compare economies, and inspect release and vintage evidence.
- Analyze inflation, purchasing power, forecasts, and economic regimes.
- Run conditional US GDP scenarios and export research briefs as PDFs.

The dashboard reads a saved snapshot. Observation periods, release dates, and model cutoffs may differ across series. The US GDP nowcast and conditional scenario tools currently cover the United States.

## Run locally on Windows

Use Python 3.12.10, Node.js 26, and an existing verified Meridian data directory with its matching model registry. The Git checkout contains the application and catalogue. The warehouse and model artifacts must be provisioned separately.

From the repository root in PowerShell, run the setup commands once.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
npm.cmd --prefix frontend ci
```

Start both services.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open the [dashboard](http://127.0.0.1:3140/dashboard). FastAPI listens on port 8765. Press Ctrl+C in the launcher terminal to stop both services. See the [local workspace guide](docs/LOCAL_WORKSPACE.md) for production builds and troubleshooting.

## Deploy to Render

Run FastAPI as a **Private Service** and Next.js as a **Web Service** in the same region. Attach a persistent disk to the backend for the verified warehouse and model artifacts. Follow the [step-by-step Render guide](docs/RENDER.md).

## Verify

From the repository root, run the catalogue validation, Python tests, and frontend checks.

```powershell
.\.venv\Scripts\python.exe -m meridian validate
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

With the workspace running, use `npm.cmd --prefix frontend run test:browser` to exercise the dashboard against the local API. The browser suite uses an installed copy of Chrome.

## Documentation

- [API reference](docs/API.md) and [OpenAPI schema](docs/openapi.json)
- [Warehouse operations](docs/WAREHOUSE.md) and [refresh guide](docs/REFRESH.md)
- [Point-in-time evidence](docs/POINT_IN_TIME.md) and [approved series catalogue](config/series_catalog.yaml)
