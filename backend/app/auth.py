"""Bearer authentication. A live, unrevoked session backs every short-lived JWT."""

import hashlib
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import schemas as s
from .models import RefreshSession, User

router = APIRouter(prefix="/auth", tags=["Authentication"])
hasher = PasswordHasher()
# Bound the number of concurrent memory-intensive Argon2 operations per process.
hash_slots = BoundedSemaphore(2)


@contextmanager
def hash_slot() -> Iterator[None]:
    if not hash_slots.acquire(blocking=False):
        raise HTTPException(503, "auth_busy", headers={"Retry-After": "2"})
    try:
        yield
    finally:
        hash_slots.release()


ISSUER = "support-api-v1"


def db_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        yield session


DB = Annotated[Session, Depends(db_session)]
Bearer = Annotated[
    HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
]


def unauthorized() -> HTTPException:
    return HTTPException(
        401, "invalid_credentials", headers={"WWW-Authenticate": "Bearer"}
    )


def current_user(request: Request, db: DB, bearer: Bearer) -> User:
    if not bearer:
        raise unauthorized()
    try:
        claims = jwt.decode(
            bearer.credentials,
            request.app.state.secret,
            algorithms=["HS256"],
            issuer=ISSUER,
            audience="support",
            options={"require": ["exp", "sub", "sid", "iat"]},
        )
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, TypeError, ValueError) as exc:
        raise unauthorized() from exc
    user = db.scalar(
        select(User)
        .join(RefreshSession)
        .where(
            User.id == user_id,
            User.is_active.is_(True),
            RefreshSession.id == claims["sid"],
            RefreshSession.revoked_at.is_(None),
            RefreshSession.expiry > datetime.now(UTC),
        )
    )
    if user is None:
        raise unauthorized()
    request.state.session_id = claims["sid"]
    return user


Actor = Annotated[User, Depends(current_user)]


def staff(user: Actor) -> User:
    if user.role not in ("agent", "admin"):
        raise HTTPException(403, "staff_required")
    return user


Staff = Annotated[User, Depends(staff)]


def admin(user: Staff) -> User:
    if user.role != "admin":
        raise HTTPException(403, "admin_required")
    return user


Admin = Annotated[User, Depends(admin)]


def create_user(
    db: Session,
    data: s.Registration,
    role: str = "customer",
    department_id: int | None = None,
) -> User:
    with hash_slot():
        password_hash = hasher.hash(data.password.get_secret_value())
    user = User(
        email=data.email.lower(),
        name=data.name,
        role=role,
        department_id=department_id,
        password_hash=password_hash,
    )
    db.add(user)
    db.commit()
    return user


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue(request: Request, db: Session, user: User) -> s.Tokens:
    now = datetime.now(UTC)
    token = secrets.token_urlsafe(48)
    session = RefreshSession(
        user_id=user.id, token_hash=fingerprint(token), expiry=now + timedelta(days=7)
    )
    db.add(session)
    db.flush()
    access = jwt.encode(
        {
            "sub": str(user.id),
            "sid": session.id,
            "iss": ISSUER,
            "aud": "support",
            "iat": now,
            "exp": now + timedelta(minutes=15),
        },
        request.app.state.secret,
        algorithm="HS256",
    )
    db.commit()
    return s.Tokens(access_token=access, refresh_token=token)


@router.post("/register", status_code=201, response_model=s.Profile)
def register(data: s.Registration, db: DB) -> User:
    return create_user(db, data)


@router.post("/login")
def login(data: s.Credentials, db: DB, request: Request) -> s.Tokens:
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    try:
        with hash_slot():
            hasher.verify(
                user.password_hash if user else request.app.state.dummy_hash,
                data.password.get_secret_value(),
            )
    except VerificationError:
        raise unauthorized() from None
    if user is None or not user.is_active:
        raise unauthorized()
    # Serialize session creation with account deactivation after the expensive hash check.
    db.refresh(user, with_for_update=True)
    if not user.is_active:
        raise unauthorized()
    return issue(request, db, user)


@router.post("/refresh")
def refresh(data: s.Refresh, db: DB, request: Request) -> s.Tokens:
    # Take locks in the same order as user deactivation. Recheck revocation
    # after waiting for the user lock so a refresh token is consumed only once.
    token_hash = fingerprint(data.refresh_token.get_secret_value())
    user = db.scalar(
        select(User)
        .join(RefreshSession)
        .where(RefreshSession.token_hash == token_hash, User.is_active.is_(True))
        .with_for_update(of=User)
    )
    if user is None:
        raise unauthorized()
    previous = db.scalar(
        select(RefreshSession)
        .where(
            RefreshSession.token_hash == token_hash,
            RefreshSession.revoked_at.is_(None),
            RefreshSession.expiry > datetime.now(UTC),
        )
        .with_for_update()
    )
    if previous is None:
        raise unauthorized()
    previous.revoked_at = datetime.now(UTC)
    return issue(request, db, user)


@router.post("/logout", status_code=204)
def logout(request: Request, db: DB, user: Actor) -> Response:
    session = db.get(RefreshSession, request.state.session_id)
    session.revoked_at = datetime.now(UTC)
    db.commit()
    return Response(status_code=204)


@router.get("/me", response_model=s.Profile)
def me(user: Actor) -> User:
    return user
