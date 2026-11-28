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

## Connect a physical iOS or Android device

1. Put your laptop and phone on the same trusted Wi-Fi and run the backend on the laptop with `python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`.
2. Find your laptop's Wi-Fi IPv4 address in network settings. You can also use `ip -4 addr` on Linux or `ipconfig` on Windows.
3. In the phone's browser, open `http://192.168.1.42:8000/health`, replacing the example IP with your laptop's IP. Use the same laptop IP and port as the mobile app's development API base URL.
4. If the phone's browser cannot connect, check the laptop firewall and whether the Wi-Fi allows devices to communicate. If the browser works but the app cannot connect, check iOS Local Network permission and App Transport Security, or Android cleartext HTTP policy. Use HTTPS or a narrowly scoped debug-only exception as required. For a browser-based preview, add its page origin to the CORS list. An HTTPS preview may also need an HTTPS API URL.

The cloud workspace is separate from your laptop's local network. Use your laptop for this physical-device workflow.

## Structure and data notes

- `app/main.py` wires the FastAPI app and its middleware. `app/config.py` reads the local configuration.
- `app/api/health.py` defines the health route and Pydantic response model. The health response is independent of the dataset and external services.
- `app/db/` reserves space for SQLite and SQLAlchemy. `app/services/analytics.py` defines the internal analytics handoff.
- `tests/test_health.py` verifies the health response using FastAPI's test client.
- `app/api/insights.py` serves the first qualifying card from the current SQLite logs and `tests/test_insights.py` checks its three response cases.

The supplied workbook describes its records as synthetic. It contains `README`, `Users` (20 fictional users), `Daily_Logs` (722 data rows) and the derived `Weekly_Activity` summary. The workbook field guide defines scales and distinguishes blank fields from days with no log. Stage 1 serves no workbook data. No repository checkout or separate challenge brief was supplied in the original workspace.
