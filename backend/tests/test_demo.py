from fastapi.testclient import TestClient

from app.main import app


def test_v9_and_api_client_are_served_together():
    with TestClient(app) as client:
        page = client.get("/demo")
        script = client.get("/wavesix-api.js")
    assert page.status_code == script.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert script.headers["content-type"].startswith("text/javascript")
    assert 'src="wavesix-api.js"' in page.text
    assert "window.WavesixApi" in script.text
