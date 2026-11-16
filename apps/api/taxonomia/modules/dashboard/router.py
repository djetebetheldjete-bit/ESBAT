"""Tableau de bord : chaque chiffre est compté dans la base au moment de la requête.

Un indicateur dont le module n'existe pas encore vaut `null` avec la phase prévue :
l'interface affiche « module prévu », jamais un zéro ou une valeur d'exemple.
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.modules.deep.models import Sample
from taxonomia.modules.files.models import StoredFile
from taxonomia.modules.genetics.models import ReferenceSequence
from taxonomia.modules.missions.models import Mission
from taxonomia.modules.observations.models import Observation, RadarCandidate
from taxonomia.modules.runs.models import Run, RunStatus
from taxonomia.modules.sources.router import source_status
from taxonomia.modules.taxonomy.models import Occurrence, Taxon
from taxonomia.modules.vault.models import Dossier

router = APIRouter(prefix="/dashboard", tags=["tableau de bord"])

GRID_DEGREES = 10
WORMS_REFRESH_DAYS = 90  # conditions WoRMS : contenu redistribué mis à jour au moins 4 fois par an
RUN_LABELS = {"worms.import": "Import WoRMS", "obis.occurrences": "Occurrences OBIS",
              "gbif.occurrences": "Occurrences GBIF", "genetics.references": "Séquences de référence",
              "multisense.analysis": "Analyse Multi-Sense", "difference.comparison": "Comparaison d'espèces",
              "evolution.tree": "Arbre de distances",
              "missions.plan": "Préparation de mission"}


@router.get("/summary")
def summary(db: Session = Depends(get_db)) -> dict:
    now = datetime.now(UTC)
    n_taxa = db.scalar(select(func.count(Taxon.id))) or 0
    n_species = db.scalar(select(func.count(Taxon.id)).where(
        func.lower(Taxon.rank) == "species", func.lower(Taxon.status) == "accepted")) or 0
    n_occ = db.scalar(select(func.count(Occurrence.id))) or 0
    n_files = db.scalar(select(func.count(StoredFile.id))) or 0
    n_radar = db.scalar(select(func.count(RadarCandidate.id))) or 0
    n_obs = db.scalar(select(func.count(Observation.id))) or 0
    n_seq = db.scalar(select(func.count(ReferenceSequence.id))) or 0
    n_dossiers = db.scalar(select(func.count(Dossier.id))) or 0
    n_missions = db.scalar(select(func.count(Mission.id))) or 0
    n_samples = db.scalar(select(func.count(Sample.id))) or 0

    cell = GRID_DEGREES
    gx = (func.floor(func.ST_X(Occurrence.geom) / cell) * cell).label("lon")
    gy = (func.floor(func.ST_Y(Occurrence.geom) / cell) * cell).label("lat")
    grid = db.execute(select(gx, gy, func.count()).group_by(gx, gy)).all()

    runs = db.scalars(select(Run).order_by(Run.started_at.desc()).limit(10)).all()
    failed = db.scalars(select(Run).where(Run.status == RunStatus.ECHOUEE.value,
                                          Run.started_at >= now - timedelta(days=7))
                        .order_by(Run.started_at.desc()).limit(5)).all()
    stale = db.scalar(select(func.count(Taxon.id)).where(
        Taxon.fetched_at < now - timedelta(days=WORMS_REFRESH_DAYS))) or 0
    sources = source_status(db)

    alerts = []
    for r in failed:
        alerts.append({"level": "erreur", "text": f"Exécution en échec : {r.title}", "detail": (r.error or "")[:200],
                       "run_id": str(r.id), "at": r.started_at})
    for s in sources:
        if s["state"] == "erreur":
            alerts.append({"level": "erreur", "text": f"{s['name']} : dernier appel en échec",
                           "detail": s["last_error"], "at": s["last_error_at"]})
    if stale:
        alerts.append({"level": "attention",
                       "text": f"{stale} fiche(s) WoRMS lue(s) il y a plus de {WORMS_REFRESH_DAYS} jours",
                       "detail": "Les conditions de WoRMS demandent une mise à jour au moins quatre fois par an.",
                       "at": None})

    return {
        "generated_at": now,
        "indicators": {
            "taxa": {"value": n_taxa}, "accepted_species": {"value": n_species},
            "occurrences": {"value": n_occ}, "files": {"value": n_files},
            "candidates": {"value": n_radar}, "observations": {"value": n_obs},
            "reference_sequences": {"value": n_seq}, "dossiers": {"value": n_dossiers},
            "missions": {"value": n_missions}, "samples": {"value": n_samples},
        },
        "distribution": {"cell_degrees": cell, "cells": [{"lon": float(x), "lat": float(y), "count": c}
                                                         for x, y, c in grid],
                         "note": "Occurrences comptées par cellule de 10° : l'effort d'observation est inégal."},
        "activity": [{"id": str(r.id), "kind": r.kind, "kind_label": RUN_LABELS.get(r.kind, r.kind), "title": r.title,
                      "status": r.status, "started_at": r.started_at, "finished_at": r.finished_at} for r in runs],
        "alerts": alerts,
        "sources": sources,
    }
