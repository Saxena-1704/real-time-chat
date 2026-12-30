from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.auth import config
from app.auth.dependencies import get_user_from_token, get_user_id_from_token
from app.auth.security import create_access_token
from app.models import User


def _login_token(client: TestClient, email: str = "alice@example.com") -> str:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_me_returns_current_user_without_password_hash(
    client: TestClient, registered_user: dict
) -> None:
    token = _login_token(client)
    response = client.get("/auth/me", headers=_bearer(token))
    assert response.status_code == 200
    assert response.json() == {
        "id": registered_user["id"],
        "username": "alice",
        "email": "alice@example.com",
        "created_at": registered_user["created_at"],
    }


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic abc123"},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer not-a-jwt"},
    ],
)
def test_me_rejects_missing_or_malformed_auth_header(
    client: TestClient, headers: dict[str, str]
) -> None:
    response = client.get("/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_rejects_expired_token(client: TestClient, registered_user: dict) -> None:
    token = create_access_token(
        data={"sub": str(registered_user["id"])},
        expires_delta=timedelta(seconds=-10),
    )
    response = client.get("/auth/me", headers=_bearer(token))
    assert response.status_code == 401
    assert response.json() == {"detail": "Could not validate credentials"}


def test_me_rejects_wrong_signature(client: TestClient, registered_user: dict) -> None:
    token = jwt.encode(
        {
            "sub": str(registered_user["id"]),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        "another-secret-key-with-more-than-32-chars",
        algorithm="HS256",
    )
    response = client.get("/auth/me", headers=_bearer(token))
    assert response.status_code == 401


def test_me_rejects_alg_none_token(client: TestClient, registered_user: dict) -> None:
    token = jwt.encode(
        {
            "sub": str(registered_user["id"]),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        key="",
        algorithm="none",
    )
    response = client.get("/auth/me", headers=_bearer(token))
    assert response.status_code == 401


@pytest.mark.parametrize("subject", [None, 123, "abc", "-1"])
def test_me_rejects_invalid_subject(
    client: TestClient, subject: object
) -> None:
    payload = {
        "sub": subject,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    token = jwt.encode(
        payload, config.auth_settings.secret_key, algorithm=config.auth_settings.algorithm
    )
    response = client.get("/auth/me", headers=_bearer(token))
    assert response.status_code == 401


def test_me_rejects_token_for_deleted_user(
    client: TestClient, db_session: Session, registered_user: dict
) -> None:
    token = _login_token(client)
    db_session.execute(delete(User).where(User.id == registered_user["id"]))
    db_session.commit()
    response = client.get("/auth/me", headers=_bearer(token))
    assert response.status_code == 401


def test_token_decode_and_user_lookup_are_reusable(
    client: TestClient, db_session: Session, registered_user: dict
) -> None:
    token = _login_token(client)
    assert get_user_id_from_token(token) == registered_user["id"]
    user = get_user_from_token(token, db_session)
    assert isinstance(user, User)
    assert user.id == registered_user["id"]
    assert user.email == "alice@example.com"


@pytest.mark.parametrize("token", ["invalid-token", ""])
def test_get_user_id_from_token_raises_401(token: str) -> None:
    with pytest.raises(HTTPException) as exc_info:
        get_user_id_from_token(token)
    assert exc_info.value.status_code == 401
    assert exc_info.value.headers == {"WWW-Authenticate": "Bearer"}
