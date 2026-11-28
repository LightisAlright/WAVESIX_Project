import pytest
from fastapi.testclient import TestClient

from app.main import app


def test_demo_profile_returns_card() -> None:
    with TestClient(app) as client:
        response = client.get("/users/U06/insight")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    card = response.json()
    assert set(card) == {"title", "summary", "evidence"}
    assert all(isinstance(value, str) and value.strip() for value in card.values())
    assert "synthetic" in card["evidence"].lower()


def test_known_profile_without_insight_returns_empty_response() -> None:
    with TestClient(app) as client:
        response = client.get("/users/U01/insight")

    assert response.status_code == 204
    assert response.content == b""


def test_unknown_profile_returns_not_found() -> None:
    with TestClient(app) as client:
        response = client.get("/users/U99/insight")

    assert response.status_code == 404
    assert response.json() == {"detail": "Unknown demo profile"}


def test_openapi_documents_not_found_body() -> None:
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()

    responses = schema["paths"]["/users/{user_id}/insight"]["get"]["responses"]
    error_ref = responses["404"]["content"]["application/json"]["schema"]["$ref"]
    error_schema = schema["components"]["schemas"][error_ref.rsplit("/", 1)[-1]]
    assert error_schema["required"] == ["detail"]
    assert error_schema["properties"]["detail"]["type"] == "string"
    assert "content" not in responses["204"]


@pytest.mark.parametrize(("user_id", "expected_status"), [("U06", 200), ("U01", 204), ("U99", 404)])
def test_refresh_matches_existing_card_contract(user_id, expected_status):
    with TestClient(app) as client:
        path = f"/users/{user_id}/insight"
        original = client.get(path)
        refresh = client.post(f"{path}/refresh")
        repeated = client.post(f"{path}/refresh")

    assert refresh.status_code == repeated.status_code == original.status_code == expected_status
    assert refresh.content == repeated.content == original.content
