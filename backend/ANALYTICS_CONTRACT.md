# B1 analytics handoff

`app/services/analytics.py` defines the internal Python interface and the JSON shape used by the B1 fixtures. This is the proposed starting point for integrating the data scientist's engine. The established [frontend API contract](API_CONTRACT.md) still sends the three-string card with `title`, `summary` and `evidence`. The backend route continues to serve its own demo fixture.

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

## B2 integration requirements

Agree with the data scientist on the engine callable, metric identifiers and units, how its methods define observation counts, and how it reports insufficient data and engine failures. The metric keys in the fixtures illustrate the interface. Decide the mapping from the storage layer's rows with the developer who owns that layer. The engine adapter should preserve the requested profile ID and reported limitations. Review any additional evidence fields needed by the engine before mapping them.

B1 covers a synchronous provider boundary and the core evidence needed by the fixtures. Confidence calibration, presentation, chart JSON and experiment suggestions remain later work. The fixtures live in tests and no application startup code loads them.

## B3 deterministic insight cards

`app/services/insight_templates.py` adds `render_insight_cards(user_id, result)`. Pass the requested profile ID and one validated `AnalyticsResult`. A mismatched ID raises `ValueError`. An empty findings list yields an empty card list. Each finding yields a JSON-ready card with `title`, `summary` and `evidence`, in provider order. The caller keeps the profile ID alongside the cards and controls which card, if any, reaches the existing single-card endpoint.

The wording uses the finding's factor, outcome and calendar lag. It labels mock findings as synthetic and displays the provider's method, observation count and estimate when supplied. Missing counts and estimates are described as unavailable. The template adds a general caution about cause. Provider limitations remain in the input result for B4, which will decide how to present them and handle confidence. The service performs no statistical calculations and uses no external AI.

`tests/test_insight_templates.py` exercises the B1 fixtures, the current frontend card shape, profile mismatch, provider order, lag phrasing and missing evidence. B3 precedes B2 so the team can review wording with synthetic findings while the real engine is being developed. The existing demo endpoint continues to serve its fixture.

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

The structured payload preserves the signed correlation, observation count, observed frequency, baseline frequency, permutation p-value, adjusted q-value, consistency, mean group difference, threshold and lag as distinct fields. In v1 both frequencies are based on valid paired observations. The first applies to the engine-defined comparison group and the second applies across the paired observations. The report omits the pattern-specific analysis dates, missing counts and coverage denominator, so those fields are `null`. Profile-wide date ranges and logging counts cannot substitute for the paired data. The evidence explanation acknowledges coincidence and limits causal interpretation. For weather findings it surfaces the v1 weather caveat where the engine reports it.

`tests/test_insight_evidence.py` covers rendering, engine label mapping, missing and conflicting inputs, profile matching, finite output and compatibility with the current card response. The B4 code can be reviewed independently of B2 through a typed profile interface. Serving processed cards through the existing endpoint requires coordination with Person A and the frontend developer.
