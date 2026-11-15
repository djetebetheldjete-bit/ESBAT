"""API du Species Difference Engine : comparaison tracée de deux taxons du catalogue."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import get_current_user
from taxonomia.modules.accounts.models import User
from taxonomia.modules.difference.engine import run_comparison
from taxonomia.modules.runs.models import Run
from taxonomia.modules.runs.service import tracked_run
from taxonomia.modules.taxonomy.models import Taxon

router = APIRouter(prefix="/difference", tags=["species difference"])


class CompareIn(BaseModel):
    taxon_a: uuid.UUID
    taxon_b: uuid.UUID


@router.post("", status_code=status.HTTP_201_CREATED)
def compare(data: CompareIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if data.taxon_a == data.taxon_b:
        raise HTTPException(422, "Choisissez deux taxons différents")
    a, b = db.get(Taxon, data.taxon_a), db.get(Taxon, data.taxon_b)
    if a is None or b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Taxon introuvable dans le catalogue")
    with tracked_run(db, kind="difference.comparison", title=f"Comparaison : {a.scientific_name} / {b.scientific_name}",
                     params={"taxon_a": str(a.id), "taxon_b": str(b.id)}, user=user) as rec:
        result = run_comparison(db, rec)
    return {"run_id": str(rec.run.id), "results": result}


@router.get("")
def history(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(Run).where(Run.kind == "difference.comparison").order_by(Run.started_at.desc())
                      .limit(30)).all()
    return {"items": [{"run_id": str(r.id), "title": r.title, "status": r.status, "started_at": r.started_at}
                      for r in rows]}


@router.get("/{run_id}")
def get_comparison(run_id: uuid.UUID, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    r = db.get(Run, run_id)
    if r is None or r.kind != "difference.comparison":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comparaison introuvable")
    return {"run_id": str(r.id), "status": r.status, "started_at": r.started_at,
            "results": (r.outputs or {}).get("results"), "error": r.error}
