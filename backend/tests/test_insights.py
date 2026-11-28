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
