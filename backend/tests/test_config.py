import pytest

from app.config import get_cors_origins

SETTING = "WAVESIX_CORS_ORIGINS"


def test_cors_accepts_explicit_origins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SETTING, " http://localhost:5173, https://example.com, http://[::1]:5173 ")

    assert get_cors_origins() == [
        "http://localhost:5173",
        "https://example.com",
        "http://[::1]:5173",
    ]


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "null",
        "localhost:5173",
        "http://localhost:5173/",
        "http://localhost:5173/path",
        "https://example.com?x=1",
        "https://example.com#fragment",
        "https://user@example.com",
        "http://localhost:70000",
    ],
)
def test_cors_rejects_invalid_origins(
    monkeypatch: pytest.MonkeyPatch, origin: str
) -> None:
    monkeypatch.setenv(SETTING, origin)

    with pytest.raises(ValueError, match=SETTING):
        get_cors_origins()
