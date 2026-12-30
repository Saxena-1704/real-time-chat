import os
import tempfile

_TEST_DIR = tempfile.mkdtemp(prefix="studysphere_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TEST_DIR, 'test.db')}"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-with-at-least-32-characters"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["JWT_ACCESS_TOKEN_EXPIRE_MINUTES"] = "30"

from collections.abc import Generator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import app.models  # noqa: E402, F401
from app.database import Base, engine, get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with Session(engine) as session:
        yield session
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def registered_user(client: TestClient) -> dict:
    return register_user(client, "alice", "alice@example.com")


def register_user(client: TestClient, username: str, email: str) -> dict:
    response = client.post(
        "/auth/register",
        json={
            "username": username,
            "email": email,
            "password": "correct-horse-battery",
        },
    )
    assert response.status_code == 201
    return response.json()


def login_user(client: TestClient, email: str) -> str:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def users_and_tokens(client: TestClient) -> tuple[dict, str, dict, str, dict, str]:
    alice = register_user(client, "alice", "alice@example.com")
    bob = register_user(client, "bob", "bob@example.com")
    carol = register_user(client, "carol", "carol@example.com")
    return (
        alice,
        login_user(client, alice["email"]),
        bob,
        login_user(client, bob["email"]),
        carol,
        login_user(client, carol["email"]),
    )
