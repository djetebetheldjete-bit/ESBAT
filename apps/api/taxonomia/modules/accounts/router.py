"""Inscription, connexion, rafraîchissement, déconnexion et profil."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from taxonomia.core.config import get_settings
from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, client_ip, get_current_user
from taxonomia.core.ratelimit import limiter
from taxonomia.core.security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    needs_rehash,
    new_refresh_token,
    password_problems,
    verify_password,
)
from taxonomia.modules.accounts.models import RefreshToken, Role, User
from taxonomia.modules.accounts.schemas import (
    LoginIn,
    PasswordChangeIn,
    ProfileUpdateIn,
    RegisterIn,
    TokenOut,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["authentification"])

REFRESH_COOKIE = "taxonomia_refresh"
COOKIE_PATH = "/api/auth"


def _set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=s.refresh_token_days * 86400,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
        path=COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)


def _issue_session(
    db: Session, user: User, response: Response, request: Request, family_id: uuid.UUID | None = None
) -> TokenOut:
    s = get_settings()
    raw, hashed = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id or uuid.uuid4(),
            token_hash=hashed,
            expires_at=datetime.now(UTC) + timedelta(days=s.refresh_token_days),
            user_agent=(request.headers.get("user-agent") or "")[:400],
        )
    )
    access, expires_in = create_access_token(user.id, user.role)
    _set_refresh_cookie(response, raw)
    return TokenOut(access_token=access, expires_in=expires_in, user=UserOut.model_validate(user))


def _weak_password(problems: list[str]) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"message": "Mot de passe trop faible", "problems": problems},
    )


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(data: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not limiter.hit(f"register:{client_ip(request)}", limit=10, window=3600):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop d'inscriptions, réessayez plus tard")
    problems = password_problems(data.password, data.email)
    if problems:
        raise _weak_password(problems)
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Un compte existe déjà avec cette adresse")
    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        organization=data.organization or None,
        role=Role.VISITEUR.value,
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    db.flush()
    audit(db, "user.register", actor=user, target=user.email, request=request)
    out = _issue_session(db, user, response, request)
    db.commit()
    return out


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    ip = client_ip(request)
    ok_ip = limiter.hit(f"login:ip:{ip}", s.login_max_attempts * 4, s.login_window_seconds)
    ok_mail = limiter.hit(f"login:mail:{data.email}", s.login_max_attempts, s.login_window_seconds)
    if not (ok_ip and ok_mail):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Trop de tentatives. Réessayez dans {s.login_window_seconds // 60} minutes.",
        )
    user = db.scalar(select(User).where(User.email == data.email))
    if not verify_password(data.password, user.password_hash if user else None) or user is None:
        audit(db, "auth.login_failed", target=data.email, request=request)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Adresse e-mail ou mot de passe incorrect")
    if not user.is_active:
        audit(db, "auth.login_inactive", actor=user, target=user.email, request=request)
        db.commit()
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Ce compte est désactivé")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)
    limiter.reset(f"login:mail:{data.email}")
    user.last_login_at = datetime.now(UTC)
    audit(db, "auth.login", actor=user, target=user.email, request=request)
    out = _issue_session(db, user, response, request)
    db.commit()
    return out


@router.post("/refresh", response_model=TokenOut)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    taxonomia_refresh: str | None = Cookie(default=None),
):
    invalid = HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expirée, reconnectez-vous")
    if not taxonomia_refresh:
        raise invalid
    now = datetime.now(UTC)
    token = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(taxonomia_refresh))
    )
    if token is None:
        _clear_refresh_cookie(response)
        raise invalid
    if token.used_at is not None or token.revoked_at is not None:
        # Réutilisation d'un jeton déjà consommé : vol probable → révocation de toute la famille.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        if token.used_at is not None:
            owner = db.get(User, token.user_id)
            audit(db, "auth.refresh_reuse", actor=owner, target=owner.email if owner else None,
                  request=request)
        db.commit()
        _clear_refresh_cookie(response)
        raise invalid
    if token.expires_at <= now:
        _clear_refresh_cookie(response)
        raise invalid
    user = db.get(User, token.user_id)
    if user is None or not user.is_active:
        _clear_refresh_cookie(response)
        raise invalid
    token.used_at = now  # rotation : chaque jeton ne sert qu'une fois
    out = _issue_session(db, user, response, request, family_id=token.family_id)
    db.commit()
    return out


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    taxonomia_refresh: str | None = Cookie(default=None),
):
    if taxonomia_refresh:
        token = db.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(taxonomia_refresh))
        )
        if token is not None:
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=datetime.now(UTC))
            )
            owner = db.get(User, token.user_id)
            audit(db, "auth.logout", actor=owner, target=owner.email if owner else None, request=request)
            db.commit()
    _clear_refresh_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(
    data: ProfileUpdateIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if field == "organization":
            value = value or None
        elif value is None:
            continue  # le nom ne peut pas être effacé
        setattr(user, field, value)
    audit(db, "user.profile_update", actor=user, target=user.email, request=request,
          details={"fields": sorted(changes)})
    db.commit()
    return user


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    data: PasswordChangeIn,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not limiter.hit(f"pwchange:{user.id}", 5, 900):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives")
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mot de passe actuel incorrect")
    problems = password_problems(data.new_password, user.email)
    if problems:
        raise _weak_password(problems)
    user.password_hash = hash_password(data.new_password)
    # Toutes les sessions existantes sont fermées
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    audit(db, "user.password_change", actor=user, target=user.email, request=request)
    db.commit()
    _clear_refresh_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
