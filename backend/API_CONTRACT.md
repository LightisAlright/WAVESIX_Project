# WAVESIX API contract

Based on the supplied standalone `wavesix-v5.html` prototype. The HTTP health check and the JavaScript insight hook described below exist today. The insight route is a proposal for the first connected demo.

## Compatibility map

| Frontend functionality | Current data and behaviour | Backend coverage and first demo scope |
| --- | --- | --- |
| App availability | The HTML has no HTTP client or API base URL. | `GET /health` is live. Use it to verify browser connectivity before wiring a card. |
| Home discovery and Discover's team insight card | `window.Wavesix.setInsight(userId, data)` accepts a known embedded profile ID and string `title`, `summary` and `evidence`. The hook keeps one card per user in memory. Home displays title and summary, and Discover displays all three fields. | Propose one read endpoint returning the hook payload directly. The frontend developer owns the HTTP bridge. |
| Discover filters, comparisons and charts | Browser logic reads embedded historical rows. Mood, Energy and Stress use indexes 20, 21 and 22 and render on a 1–5 scale. Lag is 0–3 calendar days. Each comparison shows two means and sample counts. | Keep the browser comparisons in the demo. The external card is independent of those controls. A typed, filterable comparison API can be scoped after the demo if needed. |
| Profile selection and goals | 20 embedded `{id, goal}` objects. The selected profile and goal preference are stored locally. | Reuse the embedded IDs. A profile listing or preference endpoint is deferred. |
| Calendar and historical log jump | 722 embedded 29-position rows, with IDs at indexes 0–1 and local calendar date at index 2. The calendar shows historical rows alongside local entries. | Keep the embedded history for the demo. A history reader would require an agreed named-object schema or a frontend adapter. |
| Log forms and quick mood | Browser entries are keyed by profile, date and category, with display labels as keys. Form values are mostly strings, including numeric input. Mood, energy and stress overlap across the UI's `Feelings` and `Self` concepts. | Keep check-ins in browser storage. Before any write API, agree category mapping, type conversion, edits, and whether new check-ins feed analytics. |
| Experiments and sample device sync | Seven-day experiments, check-ins and fictional watch/phone imports are browser features. | Keep local. An endpoint is unnecessary for the insight demo. |

The external card and the embedded comparisons have different inputs. The embedded comparisons use historical rows only. The insight hook accepts text and has no fields for chart values, uncertainty metadata or a suggested action. The presenter can summarise supported evidence in the `evidence` string for this prototype. The prototype provides no dedicated action slot.

Later log integration needs an explicit mapping for missing values versus zero, steps versus walking minutes, categorical sleep duration versus exact simulated sleep minutes, and form labels versus historical values. For example, the form uses `Running` and `Swimming`, while the embedded rows include `Run` and `Swim`. Simulated source labels and the form's exercise intensity have no position in the historical row shape.

## HTTP interface

### Live `GET /health`

HTTP 200, `application/json`.

```json
{"status":"ok"}
```

The endpoint confirms that the FastAPI process can serve requests. Interactive documentation is at `/docs`, with schema at `/openapi.json`.

### Proposed `GET /users/{user_id}/insight`

Use an exact profile ID from the prototype, such as `U06`. The route returns the current card for that fictional profile across Home and Discover. It takes no outcome or lag query parameters. The card should name its outcome and time relationship when relevant so switching Discover filters cannot be mistaken for changing the backend comparison.

| Status | Body and client behaviour |
| --- | --- |
| 200 | One JSON object with required, non-empty string fields `title`, `summary` and `evidence`. Pass it directly to `setInsight(userId, data)`. |
| 204 | Empty body. The profile is known and has no supported finding. Keep the built-in view. |
| 404 | JSON with a string `detail`. The profile ID is unknown. Keep the built-in view. |
| 503 | JSON with a string `detail`. The result source is unavailable. Keep the built-in view and allow retry. |

Illustrative payload for a synthetic test. Numbers here are fixture values.

```json
{
  "title": "Time outdoors and same-day mood",
  "summary": "Mood was higher on logged days with at least 20 minutes outdoors.",
  "evidence": "Same-day comparison on a 1–5 scale: 3.6 across 10 longer-outdoors days and 3.1 across 12 other days. Missing measurements were excluded. This exploratory difference does not establish cause."
}
```

Pass the user ID used for the request as the hook's first argument. Apply a response only while the requested profile is still selected, or re-request when it is selected again. If multiple requests for one profile overlap, discard superseded responses. Handle 204 before parsing JSON. A failed or empty response can fall back to the built-in view on a fresh page. The hook has no clear operation, so a card already installed for that user remains until full page reload or replacement. Agree on a clear operation with the frontend developer if in-session invalidation is needed for the demo.

### Backend implementation priority

1. Agree on the route and statuses with the frontend developer. Use the existing health endpoint to confirm the frontend origin reaches the backend.
2. Add one FastAPI GET route and one Pydantic card model in the existing structure. Adapt a known synthetic finding for the demo, then use the data scientist's structured output through the same response model. Agree on the finding selection, evidence fields and no-result signal with the data scientist. Keep numerical evidence and uncertainty upstream where available and present it as concise text at the HTTP boundary.
3. With frontend approval, wire the existing hook on initial load and profile changes, then execute the integration checks below.

`app/db/` and `app/services/` are currently reserved packages. This snapshot has no database implementation or data science adapter. The proposed route needs no SQLite schema changes, data import, new packages or browser analytics rewrite.

## Connect the browser prototype

Start the backend from `backend/` with the virtual environment active. Use port 8765 in the managed cloud terminal for this check.

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

In another terminal, serve the directory containing the supplied HTML.

```sh
python -m http.server 5173 --bind 127.0.0.1 --directory "/path/to/frontend"
```

Open `http://127.0.0.1:5173/wavesix-v5.html` in a browser on the same machine. In the console, run this connectivity probe while viewing the prototype:

```js
await (await fetch("http://127.0.0.1:8765/health")).json()
```

Expect `{status: "ok"}`. The included development config allows loopback port 5173 with both `localhost` and `127.0.0.1`. Add the exact frontend page origin to `WAVESIX_CORS_ORIGINS` for a different preview URL, then restart Uvicorn. Serve the HTML over HTTP instead of opening it as a local file. On a phone, use the host laptop's LAN IP for the frontend and API URLs, bind both servers to the LAN, and allow the resulting frontend origin. An HTTPS preview needs an API URL reachable over HTTPS. There is no HTTP bridge in the uploaded HTML, so loading it alone sends no API requests.

## End-to-end test plan

| Run when | Check | Expected result |
| --- | --- | --- |
| Now | Load the exact HTML over HTTP and fetch `/health` from the browser console. Repeat from the same page served at a port outside the allowlist. | Allowed browser origin reads the JSON. Unlisted origin cannot read the response. |
| Now | Call `window.Wavesix.setInsight(window.Wavesix.getProfile(), fixture)` with the three-string fixture above. Open Home and Discover and switch profiles. | Home shows title and summary. Discover also shows evidence. Another profile does not display that card. Switching back restores it for that session. |
| After route and bridge | Seed one fictional profile with a supported finding, another known profile without one, and request an unknown ID. | The seeded profile shows the API result. The empty case returns 204 without parsing JSON and uses the built-in view. The unknown case returns 404. |
| After route and bridge | Delay a response while switching profiles, then stop the API and repeat with a fresh page. | A late response never paints another profile. The existing UI works while the API is unavailable and after a retry. |
| Before demo | Repeat on the intended browser/device. Save a local mood or check-in, open Calendar, and change Discover's outcome and lag. | Local logging and comparisons still work. The external card retains its own outcome and lag wording. Browser traffic includes the expected health or insight requests and no log writes. |

Use fictional profiles and fixtures for every integration check.
