import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.users import AppUser

PASSWORD_HASHER = PasswordHasher(time_cost=2, memory_cost=32768, parallelism=1)
ISSUER = "nitra"
AUDIENCE = "nitra-api"


@dataclass(frozen=True)
class Principal:
    role: str
    actor_user_id: str | None
    actor_label: str


def _jwt_secret() -> str:
    secret = os.getenv("NITRA_JWT_SECRET", "")
    if len(secret.encode()) < 32 or secret.startswith("replace_"):
        raise HTTPException(status_code=503, detail="Token authentication is not configured")
    return secret


def token_ttl_minutes() -> int:
    try:
        ttl = int(os.getenv("NITRA_JWT_TTL_MINUTES", "60"))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Invalid token TTL") from exc
    if not 5 <= ttl <= 240:
        raise HTTPException(status_code=503, detail="Invalid token TTL")
    return ttl


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 1024:
        raise ValueError("Password must be between 12 and 1024 characters")
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(encoded, password)
    except (VerifyMismatchError, VerificationError):
        return False


def create_access_token(user: AppUser) -> tuple[str, int]:
    ttl = token_ttl_minutes()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.id,
        "iat": now,
        "exp": now + timedelta(minutes=ttl),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "jti": str(uuid4()),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm="HS256"), ttl * 60


def bearer_principal(authorization: str, db: Session) -> Principal:
    scheme, sep, token = authorization.partition(" ")
    if not sep or scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Invalid bearer token")
    try:
        claims = jwt.decode(
            token,
            _jwt_secret(),
            algorithms=["HS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["exp", "iat", "sub", "jti"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired bearer token") from exc
    user = db.get(AppUser, claims["sub"]) if isinstance(claims.get("sub"), str) else None
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired bearer token")
    return Principal(role=user.role, actor_user_id=user.id, actor_label=user.username)
