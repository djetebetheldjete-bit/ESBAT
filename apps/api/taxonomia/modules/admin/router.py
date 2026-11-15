"""Espace administrateur : utilisateurs, rôles, journal d'audit, état des sources."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from taxonomia.core.config import get_settings
from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, require_roles
from taxonomia.modules.accounts.models import AuditLog, Role, User
from taxonomia.modules.accounts.schemas import AdminUserUpdateIn, AuditOut, UserOut, UserPage
from taxonomia.modules.sources.registry import SOURCES

router = APIRouter(prefix="/admin", tags=["administration"])
admin_only = require_roles(Role.ADMIN)


class SourceStatus(BaseModel):
    key: str
    name: str
    url: str
    connected: bool  # False = source prévue, pas encore connectée
    phase: int
    credentials: list[str]  # noms des variables d'environnement concernées (jamais leurs valeurs)
    configured: bool
    note: str


@router.get("/users", response_model=UserPage)
def list_users(
    q: str | None = Query(default=None, max_length=100),
    role: Role | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.email).like(like),
                func.lower(User.full_name).like(like),
                func.lower(User.organization).like(like),
            )
        )
    if role:
        stmt = stmt.where(User.role == role.value)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return UserPage(
        items=[UserOut.model_validate(u) for u in items], total=total, page=page, page_size=page_size
    )


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    data: AdminUserUpdateIn,
    request: Request,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Utilisateur introuvable")
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if user.id == admin.id and (
        ("role" in changes and changes["role"] != Role.ADMIN) or changes.get("is_active") is False
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Vous ne pouvez pas retirer vos propres droits d'administrateur ni désactiver votre compte",
        )
    before = {"role": user.role, "is_active": user.is_active}
    if "role" in changes:
        user.role = Role(changes["role"]).value
    if "is_active" in changes:
        user.is_active = changes["is_active"]
    after = {"role": user.role, "is_active": user.is_active}
    if before != after:
        audit(db, "admin.user_update", actor=admin, target=user.email, request=request,
              details={"avant": before, "apres": after})
    db.commit()
    return user


@router.get("/audit", response_model=list[AuditOut])
def audit_log(
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).all()
    return [
        AuditOut(
            id=log.id, created_at=log.created_at, actor_email=email, action=log.action,
            target=log.target, ip=log.ip, details=log.details,
        )
        for log, email in rows
    ]


@router.get("/sources", response_model=list[SourceStatus])
def sources_status(_: User = Depends(admin_only)):
    """Sources et état de leurs identifiants. Les identifiants eux-mêmes ne sont jamais renvoyés."""
    s = get_settings()
    return [SourceStatus(key=src.key, name=src.name, url=src.url, connected=src.connected, phase=src.phase,
                         credentials=[f.upper() for f in src.credentials],
                         configured=all(getattr(s, f, None) for f in src.credentials),
                         note=("Aucun identifiant nécessaire." if not src.credentials else
                               "Identifiants facultatifs." if src.credentials_optional else "Identifiants requis."))
            for src in SOURCES]
