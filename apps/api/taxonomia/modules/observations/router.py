"""API des observations (Multi-Sense) et des dossiers de l'Unknown Life Radar."""

import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from geoalchemy2.shape import from_shape
from pydantic import BaseModel, Field, field_validator
from shapely.geometry import Point
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, require_roles
from taxonomia.modules.accounts.models import Role, User
from taxonomia.modules.files.models import StoredFile
from taxonomia.modules.genetics.sequences import SequenceError, clean, parse_fasta, quality
from taxonomia.modules.observations.models import Observation, ObservationEvent, ObservationStatus, RadarCandidate
from taxonomia.modules.observations.multisense import observation_point
from taxonomia.modules.runs.models import Run, RunStatus
from taxonomia.modules.runs.service import queue_run
from taxonomia.modules.taxonomy.models import Taxon

router = APIRouter(tags=["observations"])
members = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE, Role.ETUDIANT)
reviewers = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE)
identifiers = require_roles(Role.ADMIN, Role.TAXONOMISTE)

STATUS_LABELS = {"soumise": "Soumise", "analysee": "Analysée", "identifiee": "Identification validée",
                 "a_verifier": "Signalée par le radar"}


class Trait(BaseModel):
    trait: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=120)
    unit: str | None = Field(default=None, max_length=30)


class ObservationIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    observed_on: date | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    depth_m: float | None = Field(default=None, ge=0, le=11000)
    temperature_c: float | None = Field(default=None, ge=-3, le=40)
    salinity_psu: float | None = Field(default=None, ge=0, le=45)
    habitat: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(default=None, max_length=5000)
    morphology: list[Trait] = Field(default_factory=list, max_length=50)
    sequence: str | None = Field(default=None, max_length=20000)
    sequence_marker: str | None = Field(default="COI", max_length=40)
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    proposed_taxon_id: uuid.UUID | None = None

    @field_validator("observed_on")
    @classmethod
    def _past(cls, v: date | None) -> date | None:
        if v and v > datetime.now(UTC).date():
            raise ValueError("La date d'observation ne peut pas être dans le futur")
        return v


def _apply(db: Session, obs: Observation, data: ObservationIn) -> None:
    if (data.latitude is None) != (data.longitude is None):
        raise HTTPException(422, "Indiquez la latitude et la longitude, ou aucune des deux")
    seq = None
    if data.sequence and data.sequence.strip():
        try:
            records = parse_fasta(data.sequence) if data.sequence.lstrip().startswith(">") else [("", data.sequence)]
            if len(records) != 1:
                raise SequenceError("Une seule séquence par observation")
            seq = clean(records[0][1])
        except SequenceError as exc:
            raise HTTPException(422, f"Séquence refusée : {exc}") from exc
        if len(seq) < 100:
            raise HTTPException(422, f"Séquence trop courte ({len(seq)} pb, minimum 100)")
    files = [str(f) for f in data.file_ids]
    if files:
        found = set(map(str, db.scalars(select(StoredFile.id).where(StoredFile.id.in_(data.file_ids)))))
        if missing := [f for f in files if f not in found]:
            raise HTTPException(422, f"Fichier(s) introuvable(s) : {', '.join(missing)}")
    if data.proposed_taxon_id and db.get(Taxon, data.proposed_taxon_id) is None:
        raise HTTPException(422, "Le nom proposé doit être un taxon du catalogue")
    obs.title = data.title.strip()
    obs.observed_on = data.observed_on
    obs.geom = (from_shape(Point(data.longitude, data.latitude), srid=4326) if data.latitude is not None else None)
    obs.depth_m, obs.temperature_c, obs.salinity_psu = data.depth_m, data.temperature_c, data.salinity_psu
    obs.habitat, obs.description = data.habitat, data.description
    obs.morphology = [t.model_dump() for t in data.morphology]
    obs.sequence = seq
    obs.sequence_marker = data.sequence_marker if seq else None
    obs.file_ids = files
    obs.proposed_taxon_id = data.proposed_taxon_id


def _summary(db: Session, o: Observation) -> dict:
    proposed = db.get(Taxon, o.proposed_taxon_id) if o.proposed_taxon_id else None
    identified = db.get(Taxon, o.identified_taxon_id) if o.identified_taxon_id else None
    pt = observation_point(o)
    return {"id": str(o.id), "number": o.number, "ref": f"OBS-{o.number:04d}", "title": o.title,
            "status": o.status, "status_label": STATUS_LABELS[o.status], "observed_on": o.observed_on,
            "longitude": pt[0] if pt else None, "latitude": pt[1] if pt else None, "depth_m": o.depth_m,
            "proposed": {"id": str(proposed.id), "name": proposed.scientific_name} if proposed else None,
            "identified": {"id": str(identified.id), "name": identified.scientific_name} if identified else None,
            "has_sequence": bool(o.sequence), "files": len(o.file_ids or []), "created_at": o.created_at}


def _get(db: Session, obs_id: uuid.UUID) -> Observation:
    o = db.get(Observation, obs_id)
    if o is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Observation introuvable")
    return o


@router.post("/observations", status_code=status.HTTP_201_CREATED)
def create(data: ObservationIn, request: Request, user: User = Depends(members), db: Session = Depends(get_db)):
    obs = Observation(created_by=user.id, status=ObservationStatus.SOUMISE.value)
    _apply(db, obs, data)
    db.add(obs)
    db.flush()
    db.add(ObservationEvent(observation_id=obs.id, action="creation", actor_id=user.id, details={}))
    audit(db, "observation.create", actor=user, target=f"OBS-{obs.number:04d}", request=request)
    db.commit()
    return _summary(db, obs)


@router.get("/observations")
def list_observations(_: User = Depends(members), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(Observation).order_by(Observation.number.desc()).limit(200)).all()
    return {"items": [_summary(db, o) for o in rows], "total": len(rows)}


@router.get("/observations/{obs_id}")
def detail(obs_id: uuid.UUID, _: User = Depends(members), db: Session = Depends(get_db)) -> dict:
    o = _get(db, obs_id)
    files = db.scalars(select(StoredFile).where(StoredFile.id.in_([uuid.UUID(f) for f in o.file_ids or []]))).all()
    events = db.execute(select(ObservationEvent, User.full_name).outerjoin(User, User.id == ObservationEvent.actor_id)
                        .where(ObservationEvent.observation_id == o.id).order_by(ObservationEvent.at)).all()
    run = db.get(Run, o.last_analysis_run_id) if o.last_analysis_run_id else None
    pending = db.scalars(select(Run).where(Run.kind == "multisense.analysis",
                                           Run.params["observation_id"].astext == str(o.id),
                                           Run.status.in_([RunStatus.EN_ATTENTE.value, RunStatus.EN_COURS.value]))
                         ).first()
    radar = db.scalar(select(RadarCandidate).where(RadarCandidate.observation_id == o.id))
    author = db.get(User, o.created_by) if o.created_by else None
    return {**_summary(db, o), "temperature_c": o.temperature_c, "salinity_psu": o.salinity_psu,
            "habitat": o.habitat, "description": o.description, "morphology": o.morphology,
            "sequence": o.sequence, "sequence_marker": o.sequence_marker,
            "sequence_quality": quality(o.sequence) if o.sequence else None,
            "created_by": {"id": str(author.id), "name": author.full_name} if author else None,
            "identification_note": o.identification_note,
            "files_detail": [{"id": str(f.id), "name": f.original_name, "kind": f.kind, "sha256": f.sha256,
                              "size": f.size} for f in files],
            "analysis": ({"run_id": str(run.id), "status": run.status, "finished_at": run.finished_at,
                          "results": (run.outputs or {}).get("results")} if run else None),
            "pending_run": ({"run_id": str(pending.id), "status": pending.status} if pending else None),
            "radar": _radar_out(db, radar) if radar else None,
            "history": [{"action": e.action, "by": name, "at": e.at, "details": e.details} for e, name in events]}


@router.patch("/observations/{obs_id}")
def update(obs_id: uuid.UUID, data: ObservationIn, request: Request, user: User = Depends(members),
           db: Session = Depends(get_db)) -> dict:
    o = _get(db, obs_id)
    if o.created_by != user.id and user.role != Role.ADMIN.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul l'auteur peut modifier son observation")
    if o.status == ObservationStatus.IDENTIFIEE.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "Identification validée : l'observation n'est plus modifiable")
    _apply(db, o, data)
    db.add(ObservationEvent(observation_id=o.id, action="modification", actor_id=user.id, details={}))
    audit(db, "observation.update", actor=user, target=f"OBS-{o.number:04d}", request=request)
    db.commit()
    return _summary(db, o)


class AnalyzeIn(BaseModel):
    blast: bool = False


@router.post("/observations/{obs_id}/analyze", status_code=status.HTTP_202_ACCEPTED)
def analyze(obs_id: uuid.UUID, data: AnalyzeIn, user: User = Depends(members), db: Session = Depends(get_db)):
    o = _get(db, obs_id)
    if data.blast and not o.sequence:
        raise HTTPException(422, "Pas de séquence à comparer avec BLAST")
    if db.scalar(select(Run.id).where(Run.kind == "multisense.analysis",
                                      Run.params["observation_id"].astext == str(o.id),
                                      Run.status.in_([RunStatus.EN_ATTENTE.value, RunStatus.EN_COURS.value]))):
        raise HTTPException(status.HTTP_409_CONFLICT, "Une analyse est déjà en cours")
    run = queue_run(db, kind="multisense.analysis", title=f"Multi-Sense : OBS-{o.number:04d}",
                    params={"observation_id": str(o.id), "blast": data.blast}, user=user)
    return {"run_id": str(run.id)}


class IdentifyIn(BaseModel):
    taxon_id: uuid.UUID
    note: str = Field(min_length=10, max_length=3000)


@router.post("/observations/{obs_id}/identify")
def identify(obs_id: uuid.UUID, data: IdentifyIn, request: Request, user: User = Depends(identifiers),
             db: Session = Depends(get_db)) -> dict:
    o = _get(db, obs_id)
    if o.created_by == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "L'identification doit être validée par un autre taxonomiste "
                                                       "que l'auteur de l'observation")
    t = db.get(Taxon, data.taxon_id)
    if t is None:
        raise HTTPException(422, "Taxon introuvable dans le catalogue")
    o.identified_taxon_id, o.identified_by, o.identification_note = t.id, user.id, data.note.strip()
    o.status = ObservationStatus.IDENTIFIEE.value
    db.add(ObservationEvent(observation_id=o.id, action="identification", actor_id=user.id,
                            details={"taxon": t.scientific_name, "note": o.identification_note}))
    audit(db, "observation.identify", actor=user, target=f"OBS-{o.number:04d}", request=request,
          details={"taxon": t.scientific_name})
    db.commit()
    return _summary(db, o)


# --- Unknown Life Radar ----------------------------------------------------------------------------

def _radar_out(db: Session, c: RadarCandidate) -> dict:
    o = db.get(Observation, c.observation_id)
    reviewer = db.get(User, c.reviewed_by) if c.reviewed_by else None
    return {"id": str(c.id), "number": c.number, "ref": f"RAD-{c.number:04d}", "observation_id": str(o.id),
            "observation_ref": f"OBS-{o.number:04d}", "observation_title": o.title,
            "observation_author_id": str(o.created_by) if o.created_by else None, "reasons": c.reasons,
            "checks": c.checks, "level": c.level, "level_reason": c.level_reason, "run_id": str(c.run_id) if c.run_id
            else None, "review": ({"status": c.review_status, "note": c.review_note, "by": reviewer.full_name if
                                   reviewer else None, "at": c.reviewed_at} if c.review_status else None),
            "updated_at": c.updated_at}


@router.get("/radar")
def radar_list(_: User = Depends(members), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(RadarCandidate).order_by(RadarCandidate.number.desc())).all()
    return {"items": [_radar_out(db, c) for c in rows], "total": len(rows),
            "rule": "Un signalement n'est pas une nouvelle espèce : il désigne une observation que les références "
                    "publiées n'expliquent pas encore, après test des explications ordinaires."}


class ReviewIn(BaseModel):
    status: str = Field(pattern="^(explique|a_approfondir|confirme)$")
    note: str = Field(min_length=10, max_length=3000)


@router.post("/radar/{cand_id}/review")
def radar_review(cand_id: uuid.UUID, data: ReviewIn, request: Request, user: User = Depends(reviewers),
                 db: Session = Depends(get_db)) -> dict:
    c = db.get(RadarCandidate, cand_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dossier introuvable")
    o = db.get(Observation, c.observation_id)
    if o.created_by == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "La relecture doit être faite par une autre personne que "
                                                       "l'auteur de l'observation")
    if data.status == "confirme" and c.level != "N2":
        raise HTTPException(status.HTTP_409_CONFLICT, "Seul un dossier N2 (écart persistant après les tests) peut "
                                                      "être confirmé à la relecture")
    c.review_status, c.review_note = data.status, data.note.strip()
    c.reviewed_by, c.reviewed_at = user.id, datetime.now(UTC)
    db.add(ObservationEvent(observation_id=o.id, action="relecture_radar", actor_id=user.id,
                            details={"statut": data.status, "note": c.review_note}))
    audit(db, "radar.review", actor=user, target=f"RAD-{c.number:04d}", request=request,
          details={"statut": data.status})
    db.commit()
    return _radar_out(db, c)
