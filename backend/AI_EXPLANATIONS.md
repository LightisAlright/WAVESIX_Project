# B7 optional AI explanations

The deterministic templates run first. B7 can then ask a model to choose one of two approved summaries for each of up to three eligible fictional insights. The default provider is local Ollama with `qwen2.5:0.5b`, the Apache-2.0-licensed Qwen2.5-0.5B-Instruct model in Q4_K_M quantization. The weights are about 398 MB. Ollama runs as a separate process and the backend uses its existing async HTTP client. The backend runs with templates alone when AI is disabled.

## Enable for the synthetic demo

Install [Ollama](https://ollama.com/download) and start its local server if it is not already running. `OLLAMA_NO_CLOUD=1` disables Ollama's cloud features when set for the server process. Download the local model:

```sh
ollama pull qwen2.5:0.5b
```

Set `WAVESIX_AI_ENABLED=true` in the ignored local `.env` or in the process environment. Process values take precedence. The local default needs no API key or optional Python package.

| Variable | Default | Purpose |
| --- | --- | --- |
| `WAVESIX_AI_ENABLED` | `false` | Enable the optional provider |
| `WAVESIX_AI_PROVIDER` | `ollama` | Local Ollama or explicitly configured `openai` |
| `WAVESIX_AI_MODEL` | provider default | `qwen2.5:0.5b` for Ollama and `gpt-4.1-mini` for OpenAI |
| `WAVESIX_AI_OLLAMA_URL` | `http://127.0.0.1:11434` | Loopback HTTP origin for the local server |
| `WAVESIX_AI_API_KEY` | empty | Only required for the hosted `openai` option |
| `WAVESIX_AI_TIMEOUT_SECONDS` | `5` for Ollama, `3` for OpenAI | Deadline per attempt, up to 30 seconds |
| `WAVESIX_AI_MAX_OUTPUT_TOKENS` | `350` | Ollama uses a 64-token cap for its short selection response. OpenAI uses this configured limit. |
| `WAVESIX_AI_MAX_RETRIES` | `0` | Additional transient attempts, up to two |
| `WAVESIX_AI_MAX_REQUESTS` | `1` | Total request budget per call, including retries, up to three |

Set `WAVESIX_AI_ENABLED=false` to disable the provider. Callers must also explicitly identify the dataset as fictional before a request can be sent. Treat that flag as trusted backend configuration for the reviewed demo snapshot.

Existing hosted deployments can continue using the official async OpenAI SDK from `requirements-ai.txt` by setting `WAVESIX_AI_PROVIDER=openai` and providing a key. To migrate a local `.env` from the previous example, change the provider to `ollama` and remove the explicit hosted model and three-second timeout settings. An Ollama failure falls back to the template.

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

The request sends only vetted wording choices built from approved metric labels, direction, lag and the engine's confidence label. Request-local slot keys do not identify a profile or insight. The prompt receives no identifiers, historical logs, numerical statistics, user-provided text, raw limitations or experiment content. Ollama requests use loopback and bypass proxies and redirects. The hosted provider request sets `store=false`.

The versioned prompt and JSON schema restrict Ollama to returning an `A` or `B` choice for each requested slot. The backend resolves those choices to approved sentences. It checks the schema, expected slots, length and exact membership in the approved choices before accepting the batch. Arbitrary prose, including unsupported figures, causal statements or medical advice, fails this check. The summary options themselves are generated deterministically from the original evidence.

Missing or disabled configuration, unsupported insights, timeouts, service errors, malformed or rejected responses and an exhausted request budget all leave the template in place. Transient failures can retry within the attempt budget. Credential errors and invalid responses do not retry. Logs contain attempt, outcome and elapsed time. Actual inference cost and latency depend on configuration and provider response. The project adds no persistent caching.

`tests/test_ai_explanations.py` uses mocked provider responses and covers the optional configuration, privacy boundary, strict responses, field preservation and fallback paths.

## CPU benchmark

Measured the complete async summary service against Ollama 0.40.19 using the bundled fictional report at `f8d259f`. The Linux VM used an AMD EPYC 9V74, a two-CPU container limit and no GPU. The Ollama manifest digest starts with `a8b0c5157701`. Cold requests followed model unload on the running daemon. Warm requests reused the loaded model. Each batch size used three cold requests and ten warm requests.

| Insights per request | Cold median | Cold maximum | Warm median | Warm maximum | Valid choices |
| --- | --- | --- | --- | --- | --- |
| 1 | 1.90 s | 2.70 s | 0.28 s | 0.35 s | 13/13 |
| 3 | 3.03 s | 3.14 s | 0.63 s | 0.69 s | 39/39 |

The five-second local deadline covers the measured cold batches. Demo-device performance depends on its hardware and other workloads.
