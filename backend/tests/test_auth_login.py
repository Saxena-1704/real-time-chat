from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth.security import hash_password, verify_password


def test_hash_and_verify_password_roundtrip() -> None:
    hashed = hash_password("correct-horse-battery")
    assert hashed != "correct-horse-battery"
    assert hashed.startswith("$argon2id$")
    assert verify_password("correct-horse-battery", hashed) is True
    assert verify_password("incorrect-horse-battery", hashed) is False
    assert verify_password("correct-horse-battery", "not-a-valid-hash") is False
    assert verify_password("correct-horse-battery", "") is False


def test_login_success_returns_jwt_with_user_subject(
    client: TestClient, registered_user: dict
) -> None:
    response = client.post(
        "/auth/login",
        json={
            "email": registered_user["email"],
            "password": "correct-horse-battery",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 1800
    assert len(body["access_token"].split(".")) == 3

    from app.auth.security import decode_access_token

    assert decode_access_token(body["access_token"]) == registered_user["id"]
    assert datetime.now(timezone.utc).timestamp() < _get_exp(body["access_token"])


def _get_exp(token: str) -> float:
    import jwt

    from app.auth.config import auth_settings

    return jwt.decode(
        token, auth_settings.secret_key, algorithms=[auth_settings.algorithm]
    )["exp"]


def test_login_case_insensitive_email(
    client: TestClient, registered_user: dict
) -> None:
    response = client.post(
        "/auth/login",
        json={
            "email": "ALICE@EXAMPLE.COM",
            "password": "correct-horse-battery",
        },
    )
    assert response.status_code == 200
    assert "access_token" in response.json()


def test_login_wrong_password_returns_generic_401(
    client: TestClient, registered_user: dict
) -> None:
    response = client.post(
        "/auth/login",
        json={"email": registered_user["email"], "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password"}
    assert response.headers["www-authenticate"] == "Bearer"


def test_login_unknown_email_matches_wrong_password_response(
    client: TestClient, registered_user: dict
) -> None:
    unknown = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "correct-horse-battery"},
    )
    wrong_password = client.post(
        "/auth/login",
        json={"email": registered_user["email"], "password": "wrong-password"},
    )
    assert unknown.status_code == wrong_password.status_code == 401
    assert unknown.json() == wrong_password.json()
    assert unknown.headers["www-authenticate"] == "Bearer"


def test_login_invalid_email_format_returns_422(client: TestClient) -> None:
    response = client.post(
        "/auth/login", json={"email": "invalid-email", "password": "some-password"}
    )
    assert response.status_code == 422
