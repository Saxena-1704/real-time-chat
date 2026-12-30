from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import verify_password
from app.models import User


def test_register_success(client: TestClient, db_session: Session) -> None:
    response = client.post(
        "/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "password": "correct-horse-battery",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "username", "email", "created_at"}
    assert body["username"] == "alice"
    assert body["email"] == "alice@example.com"
    assert body["id"] > 0

    stored = db_session.scalar(select(User).where(User.id == body["id"]))
    assert stored is not None
    assert stored.password_hash != "correct-horse-battery"
    assert stored.password_hash.startswith("$argon2id$")
    assert verify_password("correct-horse-battery", stored.password_hash) is True
    assert verify_password("wrong-password", stored.password_hash) is False


def test_register_normalizes_email_and_username(client: TestClient) -> None:
    response = client.post(
        "/auth/register",
        json={
            "username": "  Alice  ",
            "email": "  Alice@Example.COM ",
            "password": "correct-horse-battery",
        },
    )
    assert response.status_code == 201
    assert response.json()["username"] == "Alice"
    assert response.json()["email"] == "alice@example.com"


def test_register_duplicate_email_rejected(client: TestClient) -> None:
    payload = {
        "username": "alice",
        "email": "alice@example.com",
        "password": "correct-horse-battery",
    }
    assert client.post("/auth/register", json=payload).status_code == 201

    duplicate = client.post(
        "/auth/register",
        json={**payload, "username": "alice2", "email": "ALICE@example.com"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Email already registered"}


def test_register_invalid_input_rejected(client: TestClient) -> None:
    base = {
        "username": "alice",
        "email": "alice@example.com",
        "password": "correct-horse-battery",
    }
    invalid_cases = [
        {**base, "email": "not-an-email"},
        {**base, "email": ""},
        {**base, "username": "   "},
        {**base, "username": ""},
        {**base, "password": "short"},
        {**base, "password": "   "},
        {**base, "password": "x" * 129},
        {"email": "alice@example.com", "password": "correct-horse-battery"},
    ]
    for payload in invalid_cases:
        response = client.post("/auth/register", json=payload)
        assert response.status_code == 422, payload


def test_register_legacy_mixed_case_email_blocked(
    client: TestClient, db_session: Session
) -> None:
    db_session.add(
        User(
            username="legacy",
            email="Legacy@Example.com",
            password_hash="legacy-hash",
        )
    )
    db_session.commit()

    response = client.post(
        "/auth/register",
        json={
            "username": "newuser",
            "email": "legacy@example.com",
            "password": "correct-horse-battery",
        },
    )
    assert response.status_code == 409
