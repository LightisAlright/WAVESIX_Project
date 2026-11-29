# WAVESIX backend

Stage 1 provides a FastAPI development server and a JSON liveness endpoint for mobile integration.

## Install and configure

Use Python 3.12. From the workspace root on macOS or Linux:

```sh
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

On Windows PowerShell:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set `WAVESIX_CORS_ORIGINS` to the comma-separated browser preview origins, including scheme, host and port. Use the origin as it appears in the browser, without a path or trailing slash. The example covers `http://localhost:3000`, `http://localhost:5173` and `http://127.0.0.1:5173`. Use an empty setting if you only use native clients or same-origin requests. Process environment values take precedence over `.env`. Restart the server after editing the file.

See [API_CONTRACT.md](API_CONTRACT.md) for the frontend compatibility map, browser connection steps and integration test plan.

Invalid CORS entries, including origins with trailing slashes, stop startup with a configuration error.

See [ANALYTICS_CONTRACT.md](ANALYTICS_CONTRACT.md) for the internal handoff to the statistics provider and synthetic B1 fixtures.

See [AI_EXPLANATIONS.md](AI_EXPLANATIONS.md) for optional B7 configuration and the async handoff for fictional data.

## Start and test

With the virtual environment active, from `backend/`:

```sh
python -m uvicorn app.main:app --reload
```

In another terminal, check `curl http://127.0.0.1:8000/health`. It returns HTTP 200 and `{"status":"ok"}`. On the same server, `/docs` opens Swagger UI, `/redoc` opens ReDoc and `/openapi.json` serves the schema.

After importing the workbook, try `curl -i http://127.0.0.1:8000/users/U07/insight` for a card generated from saved logs. Known profiles without a card return 204. Unknown profiles return 404. The API contract includes a browser test using the frontend's insight hook.

Run `python -m pytest` from `backend/` with the virtual environment active.

## Run the integrated V12 demo

From `backend/` with the virtual environment active, launch the demo:

```sh
python -m app.demo
```

Open [the demo](http://127.0.0.1:8000/demo). The Git checkout includes a verified SQLite seed at
`backend/demo-data/wavesix-seed.sqlite3` with 20 fictional profiles and 722 historical logs.
On first run the launcher copies the seed to `backend/wavesix.sqlite3` without
importing the workbook. Later runs reuse the local database so check-ins persist. To use a different database, set
`WAVESIX_DB_PATH` before launching. The same server serves the UI and its API.
The V12 page uses the SQLite backend at `/demo`. If you open the HTML separately
with its two JavaScript files alongside it, it uses browser-local storage. Browser-local
check-ins do not transfer to the server.

For the demonstration phone, connect both devices to the same trusted Wi-Fi.
Run `python -m app.demo --host 0.0.0.0`, then open
`http://<laptop-wifi-ip>:8000/demo` on the phone. Check `/health` first if the page
cannot connect. Use only the bundled fictional data for this demo.

Select U07 to load a bundled engine insight while the live SQLite logs populate
the rest of the page. Save a mood check-in and verify it appears in Calendar.
In Insights, choose Refresh insight to analyse the updated logs and replace the
bundled snapshot for the rest of the page session. A live analysis after a log change can take about
13 seconds on the development Mac. Start an experiment in Explore, save a day,
then reload to verify its progress. Use the Apple Watch button to import
fictional steps and sleep, and try syncing again to verify the day stays unique.
Use a second browser or private window on the same server and select U07 to
verify the saved log and experiment. Reload to see changes made in another session.

Manual meal entry and the sample scan work offline. Built-in photo AI requires a
supported browser. Live dish and nutrition lookups and weather import need internet
access. Geolocation requires a secure context, such as localhost or HTTPS.
The separate server vision service is disabled in this demo.

## Structure and data notes

- `app/main.py` wires the FastAPI app and its middleware. `app/config.py` reads the local configuration.
- `app/api/health.py` defines the health route and Pydantic response model. The health response is independent of the dataset and external services.
- `app/db/` reserves space for SQLite and SQLAlchemy. `app/services/analytics.py` defines the internal analytics handoff.
- `tests/test_health.py` verifies the health response using FastAPI's test client.
- `app/api/insights.py` serves the first qualifying card from the current SQLite logs and `tests/test_insights.py` checks its three response cases.

The supplied workbook describes its records as synthetic. It contains `README`, `Users` (20 fictional users), `Daily_Logs` (722 data rows) and the derived `Weekly_Activity` summary. The workbook field guide defines scales and distinguishes blank fields from days with no log. Stage 1 serves no workbook data. No repository checkout or separate challenge brief was supplied in the original workspace.
