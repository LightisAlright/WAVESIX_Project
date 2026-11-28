# B6 personal experiment suggestions

```python
from app.services.experiment_suggestions import suggest_experiments

result = suggest_experiments(
    processed,
    has_active_experiment=False,
    available_metric_ids=None,
)
payload = result.model_dump(mode="json")
```

Pass a B4 profile result or the B5 chart-enriched equivalent. The caller selects the profile before processing findings. If supplied, `available_metric_ids` is the set of engine metric IDs the frontend can log. The default uses the engine-to-workbook mapping in the service and the paired evidence the insight already carries. The service never reads historical rows directly. Supply `has_active_experiment=True` when the profile already has one active experiment. Person A's API enforces that limit when starting an experiment.

Each suggestion links to its insight and keeps the evidence, confidence and limitations. Templates use only mapped sleep, movement, nutrition, relaxation, relationship and self-report metrics. The mapping gives the workbook field and its existing unit or category. Sleep duration and steps can reuse the existing simulated wearable log fields. The optional prompt asks users to record their usual routine, with same-day or next-day pairing as reported by the engine. The observation period ends after seven days even with missed entries. Data sufficiency and whether the new logs align with the insight are separate questions for later evaluation.

The service prioritises B4 high confidence, then a shorter lag, then original order. It filters unsupported metrics or missing and inconsistent evidence. Opposite directions for the same comparison and lag suppress that comparison. Each metric pair appears at most once, with a maximum of three suggestions per profile. Profiles with insufficient evidence or an active experiment get an empty suggestions list. The service introduces no statistical thresholds.

`app/services/experiment_suggestions.py` contains the service and models. `tests/test_experiment_suggestions.py` exercises the real synthetic engine report, ranking, availability, compatibility and voluntary wording. The [synthetic suggestion response](tests/fixtures/experiment_suggestions.json) is an example for Discover and Personal Experiments. It carries the existing `title` and `action` start fields. The tracker records completion and a mood check-in, while daily logs carry the proposed metric pair. Persisting the suggestion-to-experiment link and assessing results remain separate.
