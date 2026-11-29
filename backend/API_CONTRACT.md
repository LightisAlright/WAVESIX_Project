# WAVESIX API contract

Based on the standalone `wavesix-v5.html` prototype. The backend serves the health check and a card generated from stored logs. The prototype exposes a JavaScript hook for displaying the card.

## Compatibility map

| Frontend functionality | Current data and behaviour | Backend coverage and first demo scope |
| --- | --- | --- |
| App availability | The HTML has no HTTP client or API base URL. | `GET /health` is live. Use it to verify browser connectivity before wiring a card. |
| Home discovery and Discover's team insight card | `window.Wavesix.setInsight(userId, data)` accepts a known embedded profile ID and string `title`, `summary` and `evidence`. The hook keeps one card per user in memory. Home displays title and summary, and Discover displays all three fields. | `GET /users/{user_id}/insight` returns the first qualifying insight for the selected profile. The frontend developer owns the HTTP bridge. |
| Discover filters, comparisons and charts | Browser logic reads embedded historical rows. Mood, Energy and Stress use indexes 20, 21 and 22 and render on a 1–5 scale. Lag is 0–3 calendar days. Each comparison shows two means and sample counts. | Keep the browser comparisons in the demo. The external card is independent of those controls. A typed, filterable comparison API can be scoped after the demo if needed. |
| Profile selection and goals | 20 embedded `{id, goal}` objects. The selected profile and goal preference are stored locally. | Reuse the embedded IDs. A profile listing or preference endpoint is deferred. |
| Calendar and historical log jump | 722 embedded 29-position rows, with IDs at indexes 0–1 and local calendar date at index 2. The calendar shows historical rows alongside local entries. | Keep the embedded history for the demo. A history reader would require an agreed named-object schema or a frontend adapter. |
| Log forms and quick mood | Browser entries are keyed by profile, date and category, with display labels as keys. Form values are mostly strings, including numeric input. Mood, energy and stress overlap across the UI's `Feelings` and `Self` concepts. | Keep check-ins in browser storage. Before any write API, agree category mapping, type conversion, edits, and whether new check-ins feed analytics. |
| Experiments and sample device sync | Seven-day experiments, check-ins and fictional watch/phone imports are browser features. | Keep local. An endpoint is unnecessary for the insight demo. |

The external card and the embedded comparisons have different inputs. The embedded comparisons use historical rows only. The insight hook accepts text and has no fields for chart values, uncertainty metadata or a suggested action. The presenter can summarise supported evidence in the `evidence` string for this prototype. The prototype provides no dedicated action slot.

Later log integration needs an explicit mapping for missing values versus zero, steps versus walking minutes, categorical sleep duration versus exact simulated sleep minutes, and form labels versus historical values. For example, the form uses `Running` and `Swimming`, while the embedded rows include `Run` and `Swim`. Simulated source labels and the form's exercise intensity have no position in the historical row shape.

## HTTP interface

### Structured insight report

Use `GET /users/{user_id}/insight-report` for the cached bundled snapshot and `POST /users/{user_id}/insight-report/refresh` to analyse the latest committed SQLite logs. The GET does not run the engine. Both return 200 with `user_id`, `source` (`snapshot` or `live`), `report_generated_at`, `data_sufficiency`, `insights` and `limitations`. An empty `insights` array represents insufficient evidence. 404 means an unknown profile and 503 means an unavailable database or report. These endpoints return data for one profile. The existing three-string routes remain available.

Each insight includes the B8 text, evidence, confidence and chart fields. Use `evidence_text` for the short evidence paragraph, `chart.points` for frequency bars, and `engine_metadata.chart` for the original v2 chart metadata. The frontend shows the first card on Home and all supported cards in Discover. A saved log marks the displayed result as stale until a successful Refresh. Live results stay in the active page session, while a full reload starts with the bundled snapshot. Restart the backend after replacing the bundled report.

For API integration, see the [B8 service contract](ANALYTICS_CONTRACT.md#b8-unified-intelligence-service). In Discover, project a selected insight through `insight.to_card()` for the existing three text fields. Person A can map `suggestions` to the proposed suggestions endpoint. Coordinate any rich evidence, chart or provenance fields with the frontend developer before exposing them. A known profile with an empty insight list can use the existing 204 response, an unknown profile can use 404, and an unavailable or invalid snapshot can use 503. Keep unexpected internal errors separate. The live routes use the B8 card projection.

### Live `GET /health`

HTTP 200, `application/json`.

```json
{"status":"ok"}
```

The endpoint confirms that the FastAPI process can serve requests. Interactive documentation is at `/docs`, with schema at `/openapi.json`.

### `GET /users/{user_id}/insight`

Use an exact profile ID from the imported database. The backend runs the V2
engine on a consistent snapshot of current SQLite logs and sends the first
published insight through the B8 card projection.

| Status | Body and client behaviour |
| --- | --- |
| 200 | One JSON object with non-empty string fields `title`, `summary` and `evidence`. Pass it to `setInsight(userId, data)`. |
| 204 | Empty body. The known profile has no qualifying insight. |
| 404 | JSON with a string `detail`. The profile ID is unknown. |
| 503 | The database or analytics report is unavailable. Keep the built-in view and allow retry. |

The engine processes the imported cohort locally to retain its regional weather
and comparison inputs. Free-text notes and wearable provenance stay in the
database. Requests use deterministic explanations for live logs.

### B5 internal chart handoff

The internal insight object adds `chart` and `chart_unavailable_reason`. The documented mock shows a [frequency bar chart](tests/fixtures/chart_pattern_frequency.json). Render each `points` entry using its `label` and `value` on a 0–100 percentage scale. V2 reports the sample size for each point. The comparison group's `sample_size` may be `null` in an older report. The comparison group is part of the all-pairs baseline. The parent insight supplies supporting evidence and confidence. When `chart` is `null`, the text card remains available.

The current GET and refresh responses retain their three text fields. Person A and the frontend developer should agree where to expose the richer payload and how Discover or a detail view will render its percentage bars, sample counts and chart-unavailable state. See [the B5 service interface](ANALYTICS_CONTRACT.md#b5-chart-ready-insight-data).

Pass the user ID used for the request as the hook's first argument. Apply a response only while the requested profile is still selected, or re-request when it is selected again. If multiple requests for one profile overlap, discard superseded responses. Handle 204 before parsing JSON. A failed or empty response can fall back to the built-in view on a fresh page. The hook has no clear operation, so a card already installed for that user remains until full page reload or replacement. Agree on a clear operation with the frontend developer if in-session invalidation is needed for the demo.

### `POST /users/{user_id}/insight/refresh`

Send the selected profile ID in the URL with an empty body. Refresh returns the
same shape and statuses as GET. Both routes reuse the previous report if its
analysis inputs match. A committed change to those inputs triggers a new
report on the next request. The first analysis can take longer than a cached request.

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

Select `U06` and run this in the same browser console to display the live card:

```js
{
  const userId = window.Wavesix.getProfile();
  const response = await fetch(
    `http://127.0.0.1:8765/users/${encodeURIComponent(userId)}/insight`
  );
  if (response.status === 200) {
    const card = await response.json();
    if (window.Wavesix.getProfile() === userId) {
      window.Wavesix.setInsight(userId, card);
    }
  }
}
```

## End-to-end test plan

| Run when | Check | Expected result |
| --- | --- | --- |
| Now | Load the exact HTML over HTTP and fetch `/health` from the browser console. Repeat from the same page served at a port outside the allowlist. | Allowed browser origin reads the JSON. Unlisted origin cannot read the response. |
| Now | Run the live card probe for `U06`. Open Home and Discover and switch profiles. | Home shows title and summary. Discover also shows evidence. Another profile does not display that card. Switching back restores it for that session. |
| Now | Request `U06`, `U01` and `U99`. | Profiles with enough evidence return a card. Profiles without enough evidence return 204 with no JSON body. Unknown profiles return 404. |
| After the frontend bridge | Delay a response while switching profiles, then stop the API and repeat with a fresh page. | A late response never paints another profile. The existing UI works while the API is unavailable and after a retry. |
| Before demo | Repeat on the intended browser/device. Save a local mood or check-in, open Calendar, and change Discover's outcome and lag. | Local logging and comparisons still work. The external card retains its own outcome and lag wording. Browser traffic includes the expected health or insight requests and no log writes. |

Use fictional profiles and fixtures for every integration check.

## A2 user and timeline reads (V6)

Import the workbook using the A1 instructions. Start the backend with
`WAVESIX_DB_PATH` set to the imported SQLite file, or import to
`wavesix.sqlite3` in the server working directory.

- GET /users returns the V6 USERS list of {id, goal} objects in user ID order.
- GET /users/{id} returns one object of that shape.
- GET /users/{id}/logs returns the V6 LOGS row arrays in calendar order.
  Optional ISO date query parameters start and end are inclusive. Invalid or
  reversed bounds return 422. No matching days returns an empty list.
- GET /users/{id}/home returns user, logged_days and last_log_date
  (null for a known user with no history). Insight cards retain their own route.

Unknown profiles return 404. An unavailable database returns 503.

## A3 save or edit a daily log

`PATCH /users/{id}/logs/{day}` accepts a local ISO calendar date and a non-empty
`measurements` object keyed by the workbook's Daily_Logs column labels. For example:

```json
{"measurements":{"Self: mood (1-5)":4,"Movement: steps":0}}
```

Omitted fields retain their values. An explicit null clears a field. The API
computes the number of wellbeing categories with saved values. A successful
request returns HTTP 200 with the saved V6 row, including its stable log ID.
New dates appear in A2 history and Home summaries. Unknown users return 404,
invalid dates or measurements return 422, and an unavailable database returns
503. Use the same writable database file for A1, A2 and A3.

## A5 personal experiments

Routes below use the prefix `/users/{user_id}/experiments`. They use the same
SQLite file as the daily logs. The first experiment creates its storage in
an existing imported database.

| Method and path | Request and result |
| --- | --- |
| POST at the prefix | Start an experiment with `title` and `action`. Repeating the same request while it is active returns it. |
| GET /active | Return the active experiment, or 204 when the profile has none. |
| GET /{experiment_id} | Read an experiment, including after it is completed or stopped. |
| PUT /{experiment_id}/check-ins/{day} | Save or replace that day's check-in with `did` (Yes or No) and integer `mood` (1–5). Day indexes run from 0 through 6, as in V8. |
| PATCH /{experiment_id} | Set `status` to `completed` or `stopped`. The saved check-ins remain readable. |

Successful requests return 200 with `id`, `title`, `action`, `status` and
`days`. The `days` object keys are the saved day indexes as strings. A
profile can have one active experiment. Starting a different one while active,
editing a closed experiment's check-ins, or changing its final status returns
409. Unknown users and experiments return 404. Invalid request fields return 422.

### B6 suggested experiments

Proposed handoff for Person A: `GET /users/{user_id}/experiments/suggestions` returns `{user_id, suggestions}` using the [B6 service](EXPERIMENT_SUGGESTIONS.md). A suggestion has status `suggested` and an `insight_id`. It is an optional preview before the user starts tracking. See the [synthetic response](tests/fixtures/experiment_suggestions.json).

When a user chooses to start, send only the suggestion's `title` and `action` to the existing start endpoint. An active experiment is an A5 record and follows the A5 lifecycle. The existing check-in form captures `did` and mood. Use existing daily logs for the suggestion's two tracked metrics. Keeping the suggestion ID on the persisted experiment and showing evaluation results are separate integration decisions.

The suggestion route is proposed. Person A should register it ahead of the existing parameterised `/{experiment_id}` route and resolve the profile and the active-experiment state before calling the service. A known profile with no eligible suggestions gets an empty list. The frontend can place the suggestion alongside its source insight and use the current title/action preview.

## A6 simulated Apple Watch sync

Send `POST /users/{user_id}/wearables/apple-watch/{day}/sync` with a local
ISO date and an empty body. The demo can fill missing steps with 8,426 and
missing sleep duration with 462 minutes, shown as “7 to 8 hours” in the V8
history row. Previously recorded values, sleep quality and other log fields
stay as entered. Syncing the same day again keeps the same log ID.

The response includes `log` (the standard V8 row), `steps_source`,
`sleep_source` and `sleep_minutes`. Source values are
`simulated_apple_watch`, `manual` or null for records without a source.
`GET /users/{user_id}/wearables/apple-watch/{day}` reads those values back.
Editing a synced measurement through the daily log endpoint records the manual
source. Editing or clearing sleep duration clears the exact watch minutes.

History and Home read the same daily log. The demo uses fixed sample data.

## Integrated V12 demo

Open `/demo` on the backend’s origin. V12 uses the same profile, SQLite log,
experiment, simulated Watch and structured insight endpoints. The V2 report remains
the source for the primary Home and Insights cards. V12’s similar-days view and
What If comparisons run in the browser on the selected profile’s saved logs.

V12 log rows retain indices 0–28. When any extra value exists, indices 29–43
append meal name, estimated kcal, food items, photo uncertainty, portion grams,
meal source, calorie source, nutrition note, weather source, weather note,
movement intensity, pain location, pain type, bloating timing and bloating
discomfort, in that order. Missing values are null. These fields use the existing
measurement payload and are excluded from V2 inputs. A PATCH with a null value
clears a field.

Experiment creation accepts optional `measure` (20 for mood, 21 for energy, 22 for
stress) and `start_date` (ISO local date). When supplied, these values are returned
with the experiment, including after check-ins. The existing numeric check-in
wire field remains `mood` for compatibility. Profile goal preferences stay in the browser.

See [the demo startup and device check](README.md#run-the-integrated-v12-demo).
