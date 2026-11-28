# B1 analytics handoff

`app/services/analytics.py` defines the internal Python interface and the JSON shape used by the B1 fixtures. This is the proposed starting point for integrating the data scientist's engine. The established [frontend API contract](API_CONTRACT.md) still sends the three-string card with `title`, `summary` and `evidence`. The Discover routes serve a B8 card generated from current SQLite logs.

See [EXPERIMENT_SUGGESTIONS.md](EXPERIMENT_SUGGESTIONS.md) for the B6 service and examples.

## B8 unified intelligence service

From `backend/`, run this minimal example with the backend virtual environment active:

```python
import asyncio
from app.services.engine_report import EngineReport
from app.services.intelligence import generate_intelligence

report = EngineReport.from_json_file("../wavesix_insights.json")
result = asyncio.run(generate_intelligence("U07", report))
print(result.model_dump_json(indent=2))
```

In async API handlers, use `await generate_intelligence(user_id, report, ...)`. The function accepts an exact profile ID and a validated `EngineReport` or trusted path. Load the report once per snapshot and pass the object to reuse it. A supplied path is read and validated off the event loop. Optional inputs are `has_active_experiment`, `available_metric_ids`, `synthetic_data`, `ai_settings` and an injectable async `ai_provider`. Caller-owned settings and the report path should come from trusted backend configuration. The response is an `IntelligenceResponse`. Use `model_dump(mode="json")` for a dictionary or `model_dump_json()` for JSON.

B2 selects one profile and passes its findings through B3/B4, B5 and B6. B7 can then choose approved text for a fictional snapshot. The returned insight retains B4 evidence and confidence, the B5 chart, B2 pattern metadata and wording provenance. V2 group counts and timeline excerpts remain available. The full analysis window and coverage remain unknown. V1 snapshots expose unavailable fields as null. Legacy unversioned reports are validated by shape. A declared `meta.schema_version` accepts 1 or 2.

| Condition | Service behavior |
| --- | --- |
| Known profile with insufficient evidence | `data_sufficiency="insufficient_evidence"`, empty insights and suggestions, and a limitation |
| Profile absent from an otherwise valid report | `KeyError` |
| Unreadable or missing report | Filesystem error |
| Invalid report data or unsupported declared version | Pydantic validation error. Duplicate comparisons also raise a validation exception (`ValueError`). |
| Optional chart, suggestion or unexpected AI component error | Preserve usable insights and record the component in `component_failures`. Affected charts are null, suggestions may be empty, and wording falls back to templates. |
| Ordinary Ollama failure, disabled model or invalid wording | Existing B7 fallback with `explanation_source="template"`. No hosted request is made. |
| Unexpected core processing failure | Error propagates for the API layer to handle. |

For the optional local model, see [AI_EXPLANATIONS.md](AI_EXPLANATIONS.md). Set `synthetic_data=True` only for the reviewed fictional snapshot and enable local Ollama in the backend settings. Evidence, chart values and experiment parameters are produced by the deterministic stages.

Generated fictional examples include [v2 with two insights and suggestions](tests/fixtures/intelligence_v2.json), [insufficient evidence and no suggestions](tests/fixtures/intelligence_insufficient.json), and [v1 with unavailable chart metadata](tests/fixtures/intelligence_v1.json). Their template wording is also the response when local AI is unavailable. To run the suite, use `python -m pytest -q -W error` and `python -m pip check` from `backend/`.

Person A supplies the trusted report and experiment state and maps the result to the existing API contracts. Keep snapshot generation and refresh decisions with Person A and the data scientist. Saved logs leave the current report unchanged. To update insights, regenerate and validate a new report and replace the loaded snapshot. Agree on refresh timing, invalidation and API exposure before connecting the frontend.

## Interface

```python
class AnalyticsProvider(Protocol):
    def analyze(self, request: AnalyticsRequest) -> AnalyticsResult: ...
```

- `AnalyticsRequest` carries one `user_id` and a list of `logs`. Each log has a local calendar `date` in `YYYY-MM-DD` form and a `measurements` map keyed by named metric identifiers. Values may be numbers, category strings, booleans or `null`. Preserve zero, explicit null and absent keys through the handoff. Neither a missing day nor a missing measurement contributes an invented value.
- `AnalyticsResult` echoes the requested `user_id`, identifies its `source` as `mock` or `engine`, and contains `findings` and run-level `limitations`. An empty findings list is a valid result. Use limitations to communicate a reported reason when one is available.
- Each finding carries a `factor`, `outcome`, `lag_days`, `evidence` and finding-specific `limitations`. Lag is measured in calendar days from factor to outcome, with zero meaning same-day. The provider supplies the method identifier, sample size and named effect estimate. Supply a unit when applicable. Unavailable sample sizes or estimates are represented as `null`. Sample size counts the observations used by the method and may differ from the number of input logs.

Use `model_validate_json` for JSON input and `model_dump(mode="json")` for JSON-ready output. The models reject unknown fields, non-finite numbers and blank identifiers. Submit at most one log per calendar date for the requested profile. The request rejects duplicate dates so the caller can resolve conflicting entries before analysis. Measurement ranges, eligibility rules and statistical methods belong to the data scientist's engine. B1 carries reported values and limitations without computing evidence, confidence or causal claims.

## Files and fixture coverage

| File | Purpose |
| --- | --- |
| `app/services/analytics.py` | Request, provider, result and evidence models |
| `app/services/__init__.py` | Services package description |
| `tests/fixtures/analytics_with_finding.json` | Fictional request and mock finding with zero, explicit null and an absent measurement |
| `tests/fixtures/analytics_no_findings.json` | Fictional request and an empty result with a limitation |
| `tests/test_analytics_contract.py` | Mock provider call, contract round trips, missing-value preservation and invalid estimate validation |
| `README.md` | Link to this contract |

From `backend/`, run `python -m pytest` with the existing dependencies installed.

## B2 engine report adapter

The v2 statistics engine (`../wavesix_insights_v2.py`) runs as an offline Excel-to-JSON job. It needs pandas, numpy and openpyxl in the batch environment. From the repository root, run:

```sh
python wavesix_insights_v2.py "/path/to/WAVESIX - Dataset.xlsx" "/path/to/report.json"
```

The committed `../wavesix_insights.json` is a synthetic demo snapshot. From `backend/`, the adapter can load it with only the existing backend dependencies:

```python
from app.services.engine_report import EngineReport
from app.services.insight_templates import render_insight_cards

report = EngineReport.from_json_file("../wavesix_insights.json")
profile = report.for_profile("U06")
result = profile.to_analytics_result()
cards = render_insight_cards(profile.user_id, result)
```

Load the report once for the snapshot you intend to serve. `report.meta.generated_at` identifies when the snapshot was produced. `EngineReport.model_validate` also accepts the dict returned by the engine's `build` function. Duplicate IDs and malformed pattern data raise validation errors. An ID absent from the snapshot raises `KeyError`. A known profile without published patterns yields an empty findings list regardless of how many tests ran.

The adapter maps the chart input and outcome IDs, timing, sample size and correlation into B1. It preserves provider order. `profile.patterns` retains the original trust label and text, evidence text, chart metadata and detailed statistics, including the adjusted q-value. V2 adds the engine's pattern ID, tone and outcome, plus the outcome scale, ordered timeline excerpt, excerpt average, and both comparison groups with their means and counts. Earlier v1 exports still load with those fields unavailable. Serialise a pattern with `model_dump(mode="json", exclude_unset=True)` to omit fields absent from that snapshot. First-week and community data, recipes and the profile-wide daily series remain outside the personal-pattern adapter.

The adapter reads precomputed results by profile ID. A change to a profile's logs requires a fresh engine export to appear in this snapshot workflow. Running the engine on live SQLite logs would require a separate input mapping and a refresh policy. The data scientist's script, database, REST routes and frontend require no changes for this adapter. B2 adds `app/services/engine_report.py` and `tests/test_engine_report.py`.

B1 covers a synchronous provider boundary and the core evidence needed by the fixtures. Confidence calibration, presentation, chart JSON and experiment suggestions remain later work. The fixtures live in tests and no application startup code loads them.

## B3 deterministic insight cards

`app/services/insight_templates.py` adds `render_insight_cards(user_id, result)`. Pass the requested profile ID and one validated `AnalyticsResult`. A mismatched ID raises `ValueError`. An empty findings list yields an empty card list. Each finding yields a JSON-ready card with `title`, `summary` and `evidence`, in provider order. The caller keeps the profile ID alongside the cards and controls which card, if any, reaches the existing single-card endpoint.

The wording uses the finding's factor, outcome and calendar lag. It labels mock findings as synthetic and displays the provider's method, observation count and estimate when supplied. Missing counts and estimates are described as unavailable. The template adds a general caution about cause. Provider limitations remain in the input result for B4, which will decide how to present them and handle confidence. The service performs no statistical calculations and uses no external AI.

`tests/test_insight_templates.py` exercises the B1 fixtures, the current frontend card shape, profile mismatch, provider order, lag phrasing and missing evidence. B3 precedes B2 so the team can review wording with synthetic findings while the real engine is being developed. The Discover routes use the B8 projection.

## B4 confidence and evidence

`app/services/insight_evidence.py` accepts the profile view supplied by the B2 report adapter. Select the profile by exact ID before processing it:

```python
from app.services.engine_report import EngineReport
from app.services.insight_evidence import process_profile_insights

report = EngineReport.from_json_file("../wavesix_insights.json")
processed = process_profile_insights("U06", report.for_profile("U06"))
payload = processed.model_dump(mode="json")
cards = [insight.to_card() for insight in processed.insights]
```

The result carries the requested profile ID, data sufficiency, limitations and a list of insights. Each insight includes a stable ID based on profile, factor, outcome and lag, the B3 title and summary, structured evidence, confidence, limitations, and an evidence explanation. The `to_card()` projection emits the three text fields accepted by the current frontend.

| Engine field | B4 handling |
| --- | --- |
| `strong` | Display as `high`, retain the original label and explain the engine's consistency check |
| `early hint` | Display as `moderate`, retain the original label and explain the limited nature of the finding |
| Unpublished, missing, unsupported or conflicting evidence | Withhold the card. When no cards remain, return `insufficient_evidence` and explain the absence. |

These levels are display labels for the engine's assessments. B4 sets no statistical thresholds and emits no probability that a finding is true. V1 does not publish a low-confidence label. The v1 engine also excludes constant series and sparse comparisons before publishing results. B4 accepts an empty result without guessing the reason and withholds inconsistent or mismatched records. Malformed raw reports are rejected by the B2 reader upstream.

The structured payload preserves the signed correlation, observation count, observed frequency, baseline frequency, permutation p-value, adjusted q-value, consistency, mean group difference, threshold and lag as distinct fields. Both frequencies use valid paired observations. The first applies to the engine-defined comparison group and the second applies across all pairs. The adapter takes `comparison_group_sample_size` from the first v2 chart group, which the engine exports as the comparison group. The v2 timeline contains up to 28 outcome observations. Its average describes that excerpt. The full analysis dates, missing counts and coverage denominator remain `null`. The evidence explanation acknowledges coincidence and limits causal interpretation. For weather findings it surfaces the weather caveat where the engine reports it.

`tests/test_insight_evidence.py` covers rendering, engine label mapping, missing and conflicting inputs, profile matching, finite output and compatibility with the current card response. The B4 code can be reviewed independently of B2 through a typed profile interface. Serving processed cards through the existing endpoint requires coordination with Person A and the frontend developer.

## B5 chart-ready insight data

`app/services/chart_data.py` adds `attach_insight_charts`. Pass the B4 profile result and serialise the returned model:

```python
from app.services.chart_data import attach_insight_charts

charted = attach_insight_charts(processed)
payload = charted.model_dump(mode="json")
```

Each eligible pattern has one primary `bar` chart. It compares the reported pattern frequency in the engine-defined comparison group with the frequency across all paired observations. Those sets overlap. Both values are percentages on a 0–100 scale, converted from the reported rates. V2 supplies the comparison-group count and the total paired count. V1 leaves the comparison-group `sample_size` as `null`. Missing dates and coverage stay `null`. The parent insight carries the B4 evidence, threshold, lag, confidence and caveats.

The chart is `null` when the finding is unsupported, insufficient or inconsistent, or when the displayed rates tie. `chart_unavailable_reason` identifies the condition. The original insight and its text-card projection remain usable. An insufficient profile still has an empty insight list.

B2 retains v2 group means and the outcome timeline for consumers that need them. The timeline gives outcome values and group membership for the excerpt. It omits numeric factor values, so it cannot supply a scatter plot. B5 keeps the existing primary frequency bars and uses the exact group counts when available.

See [the synthetic frequency bar fixture](tests/fixtures/chart_pattern_frequency.json) for the chart object. `tests/test_chart_data.py` checks the committed engine report, nulls, exact sample sizes, zero values, evidence validation and unchanged B4 output.

## A7 SQLite input

`app.db.analytics_input.load_analytics_request(db, user_id)` reads current
SQLite logs for one profile and returns a validated B1 `AnalyticsRequest`.
It keeps workbook measurement labels, explicit nulls, zeros and calendar
dates. The request omits derived category counts, free-text notes and
wearable metadata. Metric normalization belongs at the engine boundary.
A known profile with no logs yields an empty request. An unknown profile
raises `KeyError`.

A7 exports the current SQLite analysis fields to a temporary workbook for the
existing V2 engine. The last validated report is reused while the input rows
match. Logs saved by the user or wearable sync appear in the next analysis.
