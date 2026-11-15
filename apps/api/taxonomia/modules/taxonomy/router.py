"""API du catalogue scientifique : taxons WoRMS et occurrences OBIS.

Lecture publique (coordonnées des espèces sensibles floutées pour les visiteurs et les étudiants),
import réservé aux chercheurs, taxonomistes et administrateurs.
"""

import math
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from geoalchemy2.shape import to_shape
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from taxonomia.core.config import get_settings
from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, get_current_user, get_optional_user, require_roles
from taxonomia.modules.accounts.models import IMPORT_ROLES, PRECISE_COORDINATES_ROLES, Role, User
from taxonomia.modules.runs.models import Run, RunStatus
from taxonomia.modules.runs.service import queue_run, tracked_run
from taxonomia.modules.sources.http import SourceError
from taxonomia.modules.sources.registry import source
from taxonomia.modules.taxonomy import worms
from taxonomia.modules.taxonomy.models import Occurrence, Taxon

router = APIRouter(tags=["catalogue"])
importers = require_roles(*IMPORT_ROLES)
curators = require_roles(Role.ADMIN, Role.TAXONOMISTE)

BLUR_DEGREES = 1.0  # cellule d'environ 110 km à l'équateur
MAX_FEATURES = 5000
OCCURRENCE_LIMITS = [
    "Une occurrence atteste une présence observée et publiée, pas une abondance.",
    "L'absence d'occurrence dans une zone n'est pas une preuve d'absence : l'effort d'observation est inégal.",
    "Chaque jeu de données OBIS a sa propre licence et doit être cité.",
]


def taxon_summary(t: Taxon, n_occ: int | None = None) -> dict:
    return {"id": str(t.id), "aphia_id": t.aphia_id, "scientific_name": t.scientific_name, "authority": t.authority,
            "rank": t.rank, "status": t.status, "valid_name": t.valid_name, "valid_aphia_id": t.valid_aphia_id,
            "class_name": t.class_name, "family": t.family, "sensitive": t.sensitive,
            "occurrences": n_occ, "vernacular": (t.vernaculars[0]["name"] if t.vernaculars else None)}


@router.get("/taxa")
def list_taxa(
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(Taxon)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Taxon.scientific_name).like(like), func.lower(Taxon.family).like(like),
                              func.lower(Taxon.class_name).like(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Taxon.scientific_name).offset((page - 1) * page_size).limit(page_size)).all()
    counts = dict(db.execute(select(Occurrence.taxon_id, func.count()).where(
        Occurrence.taxon_id.in_([t.id for t in rows])).group_by(Occurrence.taxon_id)).all()) if rows else {}
    return {"items": [taxon_summary(t, counts.get(t.id, 0)) for t in rows], "total": total, "page": page,
            "page_size": page_size}


@router.get("/taxa/{taxon_id}")
def get_taxon(taxon_id: uuid.UUID, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    t = db.get(Taxon, taxon_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Taxon introuvable dans le catalogue")
    n_occ = db.scalar(select(func.count(Occurrence.id)).where(Occurrence.taxon_id == t.id)) or 0
    datasets = db.execute(select(Occurrence.dataset_id, Occurrence.dataset_name, func.count()).where(
        Occurrence.taxon_id == t.id, Occurrence.dataset_id.is_not(None)).group_by(
        Occurrence.dataset_id, Occurrence.dataset_name).order_by(func.count().desc()).limit(50)).all()
    depth = db.execute(select(func.min(Occurrence.min_depth_m), func.max(Occurrence.max_depth_m)).where(
        Occurrence.taxon_id == t.id)).one()
    years = db.execute(select(func.min(Occurrence.year), func.max(Occurrence.year)).where(
        Occurrence.taxon_id == t.id)).one()
    valid = None
    if t.valid_aphia_id and t.valid_aphia_id != t.aphia_id:
        v = db.scalar(select(Taxon).where(Taxon.aphia_id == t.valid_aphia_id))
        valid = {"id": str(v.id), "scientific_name": v.scientific_name} if v else None
    last_import = db.scalars(select(Run).where(Run.kind == "obis.occurrences",
                                               Run.params["taxon_id"].astext == str(t.id))
                             .order_by(Run.started_at.desc()).limit(1)).first()
    return {
        **taxon_summary(t, n_occ),
        "unaccept_reason": t.unaccept_reason, "valid_authority": t.valid_authority, "valid_taxon": valid,
        "kingdom": t.kingdom, "phylum": t.phylum, "order_name": t.order_name, "genus": t.genus,
        "classification": t.classification, "synonyms": t.synonyms, "vernaculars": t.vernaculars,
        "habitat": {"marine": t.is_marine, "brackish": t.is_brackish, "freshwater": t.is_freshwater,
                    "terrestrial": t.is_terrestrial},
        "is_extinct": t.is_extinct, "sensitive_reason": t.sensitive_reason if t.sensitive else None,
        "precise_coordinates": _precise(user) or not t.sensitive,
        "obis_total_records": t.obis_total_records,
        "occurrence_stats": {"depth_min_m": depth[0], "depth_max_m": depth[1], "year_min": years[0],
                             "year_max": years[1], "datasets": [{"id": d, "title": n, "records": c}
                                                                for d, n, c in datasets]},
        "last_occurrence_import": ({"run_id": str(last_import.id), "status": last_import.status,
                                    "started_at": last_import.started_at, "outputs": last_import.outputs,
                                    "error": last_import.error} if last_import else None),
        "provenance": {
            "worms": {"url": t.worms_url, "lsid": t.lsid, "citation": t.worms_citation,
                      "modified": t.worms_modified, "fetched_at": t.fetched_at, "sha256": t.source_sha256,
                      "run_id": str(t.run_id) if t.run_id else None},
            "obis": {"url": f"https://obis.org/taxon/{t.aphia_id}", "citation": source("obis").citation.format(
                year=datetime.now(UTC).year, date=datetime.now(UTC).date().isoformat())},
        },
        "limits": OCCURRENCE_LIMITS,
    }


def _precise(user: User | None) -> bool:
    return user is not None and user.role in PRECISE_COORDINATES_ROLES


def _blur(v: float) -> float:
    return math.floor(v / BLUR_DEGREES) * BLUR_DEGREES + BLUR_DEGREES / 2


@router.get("/taxa/{taxon_id}/occurrences")
def taxon_occurrences(taxon_id: uuid.UUID, user: User | None = Depends(get_optional_user),
                      db: Session = Depends(get_db)) -> dict:
    """Occurrences au format GeoJSON. Espèce sensible + rôle non habilité : position ramenée au centre
    d'une cellule de 1°, sans identifiant ni lieu-dit, et le floutage est indiqué."""
    t = db.get(Taxon, taxon_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Taxon introuvable dans le catalogue")
    blurred = t.sensitive and not _precise(user)
    rows = db.scalars(select(Occurrence).where(Occurrence.taxon_id == t.id)
                      .order_by(Occurrence.year.desc().nulls_last()).limit(MAX_FEATURES)).all()
    features, seen = [], set()
    for o in rows:
        p = to_shape(o.geom)
        if blurred:
            cell = (_blur(p.x), _blur(p.y))
            if cell in seen:
                continue
            seen.add(cell)
            features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": list(cell)},
                             "properties": {"blurred": True}})
            continue
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [p.x, p.y]},
                         "properties": {"id": o.source_record_id, "event_date": o.event_date, "year": o.year,
                                        "min_depth_m": o.min_depth_m, "max_depth_m": o.max_depth_m,
                                        "basis_of_record": o.basis_of_record, "dataset_id": o.dataset_id,
                                        "dataset_name": o.dataset_name, "institution": o.institution_code,
                                        "url": f"https://obis.org/occurrence/{o.source_record_id}"}})
    total = db.scalar(select(func.count(Occurrence.id)).where(Occurrence.taxon_id == t.id)) or 0
    return {"type": "FeatureCollection", "features": features,
            "meta": {"total_stored": total, "returned": len(rows), "blurred": blurred,
                     "blur_degrees": BLUR_DEGREES if blurred else None, "source": "OBIS (https://obis.org)",
                     "nature": "observation", "limits": OCCURRENCE_LIMITS}}


# --- Import depuis les bases externes -------------------------------------------------------------

@router.get("/worms/search")
def worms_search(q: str = Query(min_length=3, max_length=100), _: User = Depends(get_current_user),
                 db: Session = Depends(get_db)) -> dict:
    """Recherche en direct dans WoRMS (rien n'est ajouté au catalogue). Résultats mis en cache."""
    try:
        results = worms.search(db, q)
    except SourceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    known = set(db.scalars(select(Taxon.aphia_id).where(Taxon.aphia_id.in_([r["aphia_id"] for r in results]))))
    for r in results:
        r["in_catalog"] = r["aphia_id"] in known
    return {"query": q, "results": results, "source": "WoRMS (https://www.marinespecies.org)",
            "note": "Recherche approchée sur le nom ; 50 premiers résultats, espèces marines et saumâtres."}


class ImportIn(BaseModel):
    aphia_id: int = Field(gt=0)


@router.post("/taxa/import", status_code=status.HTTP_201_CREATED)
def import_taxon(data: ImportIn, request: Request, user: User = Depends(importers), db: Session = Depends(get_db)):
    try:
        with tracked_run(db, kind="worms.import", title=f"Import WoRMS : AphiaID {data.aphia_id}",
                         params={"aphia_id": data.aphia_id}, user=user) as rec:
            out = worms.run_import(db, rec)
    except SourceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    audit(db, "taxon.import", actor=user, target=str(data.aphia_id), request=request)
    db.commit()
    return {"taxon_id": out["taxon_id"], "run_id": str(rec.run.id)}


class OccurrenceImportIn(BaseModel):
    max_records: int = Field(default=1000, ge=1, le=100_000)


@router.post("/taxa/{taxon_id}/occurrences/import", status_code=status.HTTP_202_ACCEPTED)
def import_occurrences(taxon_id: uuid.UUID, data: OccurrenceImportIn, user: User = Depends(importers),
                       db: Session = Depends(get_db)) -> dict:
    t = db.get(Taxon, taxon_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Taxon introuvable dans le catalogue")
    limit = get_settings().obis_max_records
    if data.max_records > limit:
        raise HTTPException(422,
                            f"Au plus {limit} occurrences par demande : pour davantage, utilisez les exports "
                            "GeoParquet d'OBIS plutôt que l'API.")
    pending = db.scalar(select(Run.id).where(Run.kind == "obis.occurrences", Run.params["taxon_id"].astext == str(t.id),
                                             Run.status.in_([RunStatus.EN_ATTENTE.value, RunStatus.EN_COURS.value])))
    if pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "Un import est déjà en cours pour ce taxon")
    run = queue_run(db, kind="obis.occurrences", title=f"Occurrences OBIS : {t.scientific_name}",
                    params={"taxon_id": str(t.id), "aphia_id": t.aphia_id, "max_records": data.max_records}, user=user)
    return {"run_id": str(run.id)}


class SensitivityIn(BaseModel):
    sensitive: bool
    reason: str | None = Field(default=None, max_length=1000)


@router.patch("/taxa/{taxon_id}/sensitivity")
def set_sensitivity(taxon_id: uuid.UUID, data: SensitivityIn, request: Request, user: User = Depends(curators),
                    db: Session = Depends(get_db)) -> dict:
    t = db.get(Taxon, taxon_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Taxon introuvable dans le catalogue")
    if data.sensitive and not (data.reason or "").strip():
        raise HTTPException(422,
                            "Indiquez le motif (par exemple la catégorie UICN et sa source)")
    before = {"sensitive": t.sensitive, "reason": t.sensitive_reason}
    t.sensitive = data.sensitive
    t.sensitive_reason = data.reason.strip() if data.sensitive and data.reason else None
    audit(db, "taxon.sensitivity", actor=user, target=f"{t.scientific_name} ({t.aphia_id})", request=request,
          details={"avant": before, "apres": {"sensitive": t.sensitive, "reason": t.sensitive_reason}})
    db.commit()
    return {"sensitive": t.sensitive, "reason": t.sensitive_reason}


@router.get("/occurrences/grid")
def occurrence_grid(cell: int = Query(default=5, ge=2, le=30), taxon_id: uuid.UUID | None = None,
                    db: Session = Depends(get_db)) -> dict:
    """Nombre d'occurrences et de taxons par cellule. Cellules de 2° au moins : jamais plus fin que le
    floutage des espèces sensibles."""
    gx = (func.floor(func.ST_X(Occurrence.geom) / cell) * cell).label("lon")
    gy = (func.floor(func.ST_Y(Occurrence.geom) / cell) * cell).label("lat")
    stmt = select(gx, gy, func.count(), func.count(func.distinct(Occurrence.taxon_id))).group_by(gx, gy)
    if taxon_id:
        stmt = stmt.where(Occurrence.taxon_id == taxon_id)
    rows = db.execute(stmt).all()
    return {"cell_degrees": cell, "cells": [{"lon": float(x), "lat": float(y), "count": n, "taxa": k}
                                            for x, y, n, k in rows],
            "limits": OCCURRENCE_LIMITS}
