import os
from dataclasses import dataclass

DEFAULT_ALGORITHM = "HS256"
DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES = 30
MIN_SECRET_KEY_LENGTH = 32


@dataclass(frozen=True)
class AuthSettings:
    secret_key: str
    algorithm: str = DEFAULT_ALGORITHM
    access_token_expire_minutes: int = DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES


def load_auth_settings() -> AuthSettings:
    secret_key = os.getenv("JWT_SECRET_KEY", "")
    if len(secret_key) < MIN_SECRET_KEY_LENGTH:
        raise RuntimeError(
            "JWT_SECRET_KEY must be set to at least 32 characters in the environment"
        )

    algorithm = os.getenv("JWT_ALGORITHM", DEFAULT_ALGORITHM).upper()
    if algorithm != DEFAULT_ALGORITHM:
        raise RuntimeError(f"Unsupported JWT_ALGORITHM: {algorithm}")

    raw_expire = os.getenv(
        "JWT_ACCESS_TOKEN_EXPIRE_MINUTES", str(DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    try:
        expire_minutes = int(raw_expire)
    except ValueError as exc:
        raise RuntimeError("JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be an integer") from exc
    if expire_minutes <= 0:
        raise RuntimeError("JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be positive")

    return AuthSettings(
        secret_key=secret_key,
        algorithm=algorithm,
        access_token_expire_minutes=expire_minutes,
    )


auth_settings = load_auth_settings()
