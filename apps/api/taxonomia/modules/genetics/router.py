"""Séquences de référence d'un taxon, images de référence, rapprochement et occurrences GBIF."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import get_current_user, require_roles
from taxonomia.modules.accounts.models import IMPORT_ROLES, User
from taxonomia.modules.genetics.models import ReferenceSequence
from taxonomia.modules.runs.models import Run, RunStatus
from taxonomia.modules.runs.service import queue_run
from taxonomia.modules.sources.http import SourceError
from taxonomia.modules.taxonomy import fathomnet, gbif
from taxonomia.modules.taxonomy.models import Taxon

router = APIRouter(tags=["références"])
importers = require_roles(*IMPORT_ROLES)


def _taxon(db: Session, taxon_id: uuid.UUID) -> Taxon:
    t = db.get(Taxon, taxon_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Taxon introuvable dans le catalogue")
    return t


def _pending(db: Session, kind: str, key: str, value: str) -> bool:
    return bool(db.scalar(select(Run.id).where(Run.kind == kind, Run.params[key].astext == value,
                                               Run.status.in_([RunStatus.EN_ATTENTE.value, RunStatus.EN_COURS.value]))))


def _refs_query(t: Taxon):
    return select(ReferenceSequence).where(or_(ReferenceSequence.taxon_id == t.id,
                                               ReferenceSequence.scientific_name == t.scientific_name))


@router.get("/taxa/{taxon_id}/references")
def list_references(taxon_id: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    t = _taxon(db, taxon_id)
    rows = db.scalars(_refs_query(t).order_by(ReferenceSequence.source_key, ReferenceSequence.accession)).all()
    by_source = dict(db.execute(select(ReferenceSequence.source_key, func.count()).where(
        or_(ReferenceSequence.taxon_id == t.id, ReferenceSequence.scientific_name == t.scientific_name))
        .group_by(ReferenceSequence.source_key)).all())
    last = db.scalars(select(Run).where(Run.kind == "genetics.references", Run.params["name"].astext ==
                                        t.scientific_name).order_by(Run.started_at.desc()).limit(1)).first()
    return {"items": [{"source": r.source_key, "accession": r.accession, "name": r.scientific_name,
                       "marker": r.marker, "length": r.length, "bin_uri": r.bin_uri, "country": r.country,
                       "genbank_accession": r.genbank_accession, "url": r.url, "fetched_at": r.fetched_at}
                      for r in rows[:500]],
            "total": len(rows), "by_source": by_source,
            "last_import": ({"run_id": str(last.id), "status": last.status, "started_at": last.started_at,
                             "error": last.error, "outputs": last.outputs} if last else None),
            "limits": ["Chaque séquence est rattachée au nom sous lequel elle a été déposée ; des erreurs "
                       "d'identification existent chez les fournisseurs.",
                       "Marqueur importé : COI (code-barres ADN des animaux) ; d'autres groupes (algues, "
                       "éponges, coraux) demandent d'autres marqueurs."]}


@router.get("/taxa/{taxon_id}/references.fasta", response_class=PlainTextResponse)
def references_fasta(taxon_id: uuid.UUID, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = _taxon(db, taxon_id)
    rows = db.scalars(_refs_query(t)).all()
    return "".join(f">{r.source_key}|{r.accession}|{r.scientific_name}\n{r.sequence}\n" for r in rows)


class RefImportIn(BaseModel):
    sources: list[str] = Field(default_factory=lambda: ["ncbi", "bold"])


@router.post("/taxa/{taxon_id}/references/import", status_code=status.HTTP_202_ACCEPTED)
def import_refs(taxon_id: uuid.UUID, data: RefImportIn, user: User = Depends(importers),
                db: Session = Depends(get_db)) -> dict:
    t = _taxon(db, taxon_id)
    sources = [s for s in data.sources if s in ("ncbi", "bold")]
    if not sources:
        raise HTTPException(422, "Sources possibles : ncbi, bold")
    if _pending(db, "genetics.references", "name", t.scientific_name):
        raise HTTPException(status.HTTP_409_CONFLICT, "Un import de séquences est déjà en cours pour ce taxon")
    run = queue_run(db, kind="genetics.references", title=f"Séquences COI : {t.scientific_name}",
                    params={"name": t.scientific_name, "sources": sources, "taxon_id": str(t.id)}, user=user)
    return {"run_id": str(run.id)}


@router.get("/taxa/{taxon_id}/gbif")
def gbif_match(taxon_id: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    t = _taxon(db, taxon_id)
    try:
        m = gbif.match(db, t)
    except SourceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    db.commit()
    return m


class GbifImportIn(BaseModel):
    max_records: int = Field(default=1000, ge=1, le=5000)


@router.post("/taxa/{taxon_id}/gbif/import", status_code=status.HTTP_202_ACCEPTED)
def gbif_import(taxon_id: uuid.UUID, data: GbifImportIn, user: User = Depends(importers),
                db: Session = Depends(get_db)) -> dict:
    t = _taxon(db, taxon_id)
    if _pending(db, "gbif.occurrences", "taxon_id", str(t.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Un import GBIF est déjà en cours pour ce taxon")
    run = queue_run(db, kind="gbif.occurrences", title=f"Occurrences GBIF : {t.scientific_name}",
                    params={"taxon_id": str(t.id), "max_records": data.max_records}, user=user)
    return {"run_id": str(run.id)}


@router.get("/taxa/{taxon_id}/images")
def reference_images(taxon_id: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    t = _taxon(db, taxon_id)
    try:
        return fathomnet.reference_images(db, t.scientific_name)
    except SourceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
