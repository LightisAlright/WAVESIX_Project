import json
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from pydantic import ValidationError

from app.services.analytics import AnalyticsProvider, AnalyticsRequest, AnalyticsResult

FIXTURES = Path(__file__).with_name("fixtures")


@pytest.mark.parametrize(
    ("fixture_name", "expected_findings"),
    [("analytics_with_finding", 1), ("analytics_no_findings", 0)],
)
def test_mock_provider_round_trips_contract(
    fixture_name: str, expected_findings: int
) -> None:
    payload = json.loads((FIXTURES / f"{fixture_name}.json").read_text(encoding="utf-8"))
    request = AnalyticsRequest.model_validate_json(json.dumps(payload["request"]))
    result = AnalyticsResult.model_validate_json(json.dumps(payload["result"]))
    provider = create_autospec(AnalyticsProvider, instance=True, spec_set=True)
    provider.analyze.return_value = result

    received = provider.analyze(request)

    provider.analyze.assert_called_once_with(request)
    assert received.user_id == request.user_id
    assert received.source == "mock"
    assert len(received.findings) == expected_findings
    assert request.model_dump(mode="json") == payload["request"]
    assert received.model_dump(mode="json") == payload["result"]


def test_measurements_keep_zero_null_and_absence_distinct() -> None:
    payload = json.loads(
        (FIXTURES / "analytics_with_finding.json").read_text(encoding="utf-8")
    )
    request = AnalyticsRequest.model_validate_json(json.dumps(payload["request"]))

    zero = request.logs[0].measurements["outdoor_minutes"]
    assert type(zero) is int and zero == 0
    assert request.logs[1].measurements["sleep_quality"] is None
    assert "sleep_quality" not in request.logs[2].measurements
    assert request.logs[3].measurements["mood"] is None


def test_result_rejects_non_finite_estimates() -> None:
    payload = json.loads(
        (FIXTURES / "analytics_with_finding.json").read_text(encoding="utf-8")
    )
    payload["result"]["findings"][0]["evidence"]["estimate"]["value"] = float("nan")

    with pytest.raises(ValidationError, match="finite number"):
        AnalyticsResult.model_validate_json(json.dumps(payload["result"]))


@pytest.mark.parametrize("identifier", ["", "   ", "\t"])
def test_request_rejects_blank_identifiers(identifier: str) -> None:
    log = {"date": "2026-08-01", "measurements": {identifier: 0}}

    with pytest.raises(ValidationError, match="non-whitespace"):
        AnalyticsRequest.model_validate_json(json.dumps({"user_id": "U06", "logs": [log]}))
    with pytest.raises(ValidationError, match="non-whitespace"):
        AnalyticsRequest.model_validate_json(json.dumps({"user_id": identifier, "logs": []}))


@pytest.mark.parametrize("field", ["factor", "outcome", "method", "name"])
def test_result_rejects_blank_finding_identifiers(field: str) -> None:
    payload = json.loads(
        (FIXTURES / "analytics_with_finding.json").read_text(encoding="utf-8")
    )
    finding = payload["result"]["findings"][0]
    target = {
        "factor": finding,
        "outcome": finding,
        "method": finding["evidence"],
        "name": finding["evidence"]["estimate"],
    }[field]
    target[field] = " "

    with pytest.raises(ValidationError, match="non-whitespace"):
        AnalyticsResult.model_validate_json(json.dumps(payload["result"]))


def test_request_rejects_duplicate_dates() -> None:
    payload = json.loads(
        (FIXTURES / "analytics_with_finding.json").read_text(encoding="utf-8")
    )["request"]
    payload["logs"].append({"date": "2026-08-01", "measurements": {"mood": 5}})

    with pytest.raises(ValidationError, match="Duplicate log date: 2026-08-01"):
        AnalyticsRequest.model_validate_json(json.dumps(payload))
