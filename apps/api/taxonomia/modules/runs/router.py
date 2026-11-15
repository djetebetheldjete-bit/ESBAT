"""Consultation du registre des exécutions (utilisateurs connectés)."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import get_current_user
from taxonomia.modules.accounts.models import User
from taxonomia.modules.runs.models import Run

router = APIRouter(prefix="/runs", tags=["exécutions"])


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    title: str
    status: str
    trigger: str
    started_by_email: str | None = None
    code_version: str
    app_version: str
    environment: dict
    params: dict
    inputs: list
    outputs: dict
    log: str
    error: str | None
    replay_of: uuid.UUID | None
    started_at: datetime
    finished_at: datetime | None


class RunPage(BaseModel):
    items: list[RunOut]
    total: int


def _out(run: Run, email: str | None) -> RunOut:
    out = RunOut.model_validate(run)
    out.started_by_email = email
    return out


@router.get("", response_model=RunPage)
def list_runs(
    kind: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Run, User.email).outerjoin(User, User.id == Run.started_by)
    count = select(func.count(Run.id))
    if kind:
        stmt = stmt.where(Run.kind == kind)
        count = count.where(Run.kind == kind)
    rows = db.execute(stmt.order_by(Run.started_at.desc()).limit(limit)).all()
    return RunPage(items=[_out(r, e) for r, e in rows], total=db.scalar(count) or 0)


@router.get("/{run_id}", response_model=RunOut)
def get_run(run_id: uuid.UUID, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.execute(
        select(Run, User.email).outerjoin(User, User.id == Run.started_by).where(Run.id == run_id)
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exécution introuvable")
    return _out(*row)
