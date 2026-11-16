"""API d'Evolutionary Intelligence : arbres de distances tracés dans le registre des exécutions."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import get_current_user, require_roles
from taxonomia.modules.accounts.models import Role, User
from taxonomia.modules.evolution.engine import MAX_PER_TAXON, TreeError, run_tree
from taxonomia.modules.runs.models import Run
from taxonomia.modules.runs.service import tracked_run

router = APIRouter(prefix="/evolution", tags=["evolutionary intelligence"])
members = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE, Role.ETUDIANT)


class TreeIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    taxon_ids: list[uuid.UUID] = Field(default_factory=list, max_length=40)
    observation_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    max_per_taxon: int = Field(default=MAX_PER_TAXON, ge=1, le=30)


@router.post("/trees", status_code=status.HTTP_201_CREATED)
def create_tree(data: TreeIn, user: User = Depends(members), db: Session = Depends(get_db)) -> dict:
    if not data.taxon_ids and not data.observation_ids:
        raise HTTPException(422, "Choisissez des taxons ou des observations")
    params = {"taxon_ids": [str(t) for t in data.taxon_ids], "observation_ids": [str(o) for o in data.observation_ids],
              "max_per_taxon": data.max_per_taxon}
    try:
        with tracked_run(db, kind="evolution.tree", title=data.title or "Arbre de distances (COI)", params=params,
                         user=user) as rec:
            res = run_tree(db, rec)
    except TreeError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"run_id": str(rec.run.id), "results": res}


@router.get("/trees")
def list_trees(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(Run).where(Run.kind == "evolution.tree").order_by(Run.started_at.desc()).limit(50)).all()
    return {"items": [{"run_id": str(r.id), "title": r.title, "status": r.status, "started_at": r.started_at,
                       "leaves": ((r.outputs or {}).get("results") or {}).get("leaves")} for r in rows]}


@router.get("/trees/{run_id}")
def get_tree(run_id: uuid.UUID, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    r = db.get(Run, run_id)
    if r is None or r.kind != "evolution.tree":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Arbre introuvable")
    return {"run_id": str(r.id), "title": r.title, "status": r.status, "started_at": r.started_at,
            "results": (r.outputs or {}).get("results"), "error": r.error}
