import pytest

from app.auth.config import load_auth_settings


def test_load_auth_settings_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 32)
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "45")
    settings = load_auth_settings()
    assert settings.secret_key == "x" * 32
    assert settings.algorithm == "HS256"
    assert settings.access_token_expire_minutes == 45


def test_load_auth_settings_requires_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        load_auth_settings()

    monkeypatch.setenv("JWT_SECRET_KEY", "too-short")
    with pytest.raises(RuntimeError, match="32 characters"):
        load_auth_settings()


def test_load_auth_settings_rejects_bad_algorithm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 32)
    monkeypatch.setenv("JWT_ALGORITHM", "none")
    with pytest.raises(RuntimeError, match="Unsupported JWT_ALGORITHM"):
        load_auth_settings()


@pytest.mark.parametrize("raw_expire", ["abc", "0", "-5"])
def test_load_auth_settings_rejects_invalid_expiry(
    monkeypatch: pytest.MonkeyPatch, raw_expire: str
) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 32)
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", raw_expire)
    with pytest.raises(RuntimeError):
        load_auth_settings()
