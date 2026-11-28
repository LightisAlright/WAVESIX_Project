# B7 optional AI explanations

The deterministic templates run first. B7 can then ask OpenAI to choose one of two approved summaries for each of up to three eligible fictional insights. The default model is `gpt-4.1-mini`, a smaller model with support for strict structured JSON responses. WAVESIX uses the official async Python SDK. The default backend installation and test suite work without the SDK or credentials.

## Enable for the synthetic demo

From `backend/`, install `requirements-ai.txt` in the existing virtual environment. Set the following values in the ignored local `.env` or in the process environment. Process values take precedence.

| Variable | Default | Purpose |
| --- | --- | --- |
| `WAVESIX_AI_ENABLED` | `false` | Enable the optional provider |
| `WAVESIX_AI_PROVIDER` | `openai` | Supported hosted provider |
| `WAVESIX_AI_MODEL` | `gpt-4.1-mini` | Model supporting Responses structured outputs |
| `WAVESIX_AI_API_KEY` | empty | Set locally with a valid provider key |
| `WAVESIX_AI_TIMEOUT_SECONDS` | `3` | Deadline per attempt, up to 30 seconds |
| `WAVESIX_AI_MAX_OUTPUT_TOKENS` | `350` | Limit each response to 64–1,000 tokens |
| `WAVESIX_AI_MAX_RETRIES` | `0` | Additional transient attempts, up to two |
| `WAVESIX_AI_MAX_REQUESTS` | `1` | Total request budget per call, including retries, up to three |

Set `WAVESIX_AI_ENABLED=false` to disable the provider. Callers must also explicitly identify the dataset as fictional before a request can be sent. Treat that flag as trusted backend configuration for the reviewed demo snapshot.

## Service handoff

After B4 or B5, and after generating any B6 suggestions, call:

```python
from app.services.ai_explanations import enhance_insight_explanations

results = await enhance_insight_explanations(charted.insights, synthetic_data=True)
cards = [result.insight.to_card() for result in results]
sources = [result.source for result in results]
```

Keep the existing B6 suggestion payload alongside these cards. An `ExplanationResult` contains the original insight or a copy with a different summary, plus `source` set to `ai` or `template`. The source is wording provenance. Statistical confidence stays in the original insight. Evidence, IDs, confidence, chart data, and experiment parameters remain controlled by the existing pipeline. The async service has no database dependency. Person A owns any REST wiring and a caller can inject an async provider using `ExplanationProvider`.

An example approved summary for a fictional same-day finding is “In your logs, higher sleep duration tended to go with higher energy ratings on the same log date. The engine flagged this as an early hint.” The existing evidence and limitations accompany it. More technical evidence, cross-insight comparisons and experiment instructions remain with the deterministic services.

## Validation and fallback

The request sends only vetted wording choices built from approved metric labels, direction, lag and the engine's confidence label. Request-local slot keys do not identify a profile or insight. The prompt receives no identifiers, historical logs, numerical statistics, user-provided text, raw limitations or experiment content. The provider request sets `store=false`.

The versioned prompt and JSON schema restrict the model to choosing complete, approved sentences. The service checks the schema, expected slots, length and exact membership in the approved choices before accepting the batch. Arbitrary prose, including unsupported figures, causal statements or medical advice, fails this check. The summary options themselves are generated deterministically from the original evidence. This approach limits flexibility and avoids an additional validation model.

Missing or disabled configuration, unsupported insights, timeouts, service errors, malformed or rejected responses and an exhausted request budget all leave the template in place. Transient failures can retry within the attempt budget. Credential errors and invalid responses do not retry. Logs contain attempt, outcome and elapsed time. Actual inference cost and latency depend on configuration and provider response. The project adds no persistent caching.

`tests/test_ai_explanations.py` uses mocked provider responses and covers the optional configuration, privacy boundary, strict responses, field preservation and fallback paths.
