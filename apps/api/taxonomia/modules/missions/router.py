"""API de l'Ocean Mission Planner."""

import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from geoalchemy2.shape import from_shape, to_shape
from pydantic import BaseModel, Field, field_validator, model_validator
from shapely.geometry import box, mapping
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, require_roles
from taxonomia.modules.accounts.models import Role, User
from taxonomia.modules.deep.models import Vehicle
from taxonomia.modules.missions.models import WAYPOINT_ACTIONS, Mission, MissionCheck, MissionEvent
from taxonomia.modules.missions.planner import analyze, waypoint_problems
from taxonomia.modules.observations.models import Observation
from taxonomia.modules.runs.models import Run
from taxonomia.modules.runs.service import tracked_run
from taxonomia.modules.taxonomy.models import Taxon

router = APIRouter(prefix="/missions", tags=["missions"])
members = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE, Role.ETUDIANT)
signers = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE)
approvers = require_roles(Role.ADMIN, Role.CHERCHEUR)

# Contrôles avant plongée. « critique » : signé par une autre personne que l'auteur de la mission.
CHECKS = [
    {"key": "autorisations", "critical": False,
     "label": "Autorisations de recherche scientifique marine de l'État côtier et des aires protégées obtenues"},
    {"key": "ressources_genetiques", "critical": False,
     "label": "Accès aux ressources génétiques : conditions du Protocole de Nagoya vérifiées pour le pays concerné"},
    {"key": "navire", "critical": False, "label": "Navire support, équipage et moyens de récupération confirmés"},
    {"key": "meteo", "critical": False, "label": "Météo et état de la mer vérifiés pour la fenêtre de mission"},
    {"key": "bathymetrie", "critical": False,
     "label": "Bathymétrie et obstacles de la zone examinés, source citée"},
    {"key": "navigation", "critical": True,
     "label": "Navigation en plongée : centrale inertielle et loch Doppler, recalage acoustique (USBL ou LBL). "
              "Aucun GPS ni radio sous l'eau"},
    {"key": "communications", "critical": True,
     "label": "Liaison acoustique et conduite à tenir en cas de perte de liaison définies"},
    {"key": "securite", "critical": True,
     "label": "Système de sécurité indépendant testé avant plongée : largage du lest, remontée d'urgence, "
              "arrêt des actionneurs"},
    {"key": "echantillons", "critical": False,
     "label": "Matériel de prélèvement propre, étiquettes et chaîne de conservation prêts"},
]
CHECK_KEYS = {c["key"]: c for c in CHECKS}
STATUS_LABELS = {"brouillon": "Brouillon", "soumise": "Soumise", "approuvee": "Approuvée", "prete": "Prête",
                 "en_cours": "En cours", "terminee": "Terminée", "annulee": "Annulée"}


class WaypointIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    depth_m: float = Field(ge=0, le=11000)
    action: str = "observation"
    note: str | None = Field(default=None, max_length=500)

    @field_validator("action")
    @classmethod
    def _a(cls, v: str) -> str:
        if v not in WAYPOINT_ACTIONS:
            raise ValueError("Action attendue : transit, observation ou prelevement")
        return v


class MissionIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    objective: str = Field(min_length=10, max_length=5000)
    lat_min: float = Field(ge=-90, le=90)
    lat_max: float = Field(ge=-90, le=90)
    lon_min: float = Field(ge=-180, le=180)
    lon_max: float = Field(ge=-180, le=180)
    min_depth_m: float = Field(ge=0, le=11000)
    max_depth_m: float = Field(ge=0, le=11000)
    start_date: date | None = None
    end_date: date | None = None
    vehicle_id: uuid.UUID | None = None
    target_taxon_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    target_observation_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    waypoints: list[WaypointIn] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _ranges(self):
        if self.lat_min >= self.lat_max or self.lon_min >= self.lon_max:
            raise ValueError("La zone doit avoir un minimum inférieur au maximum (zone traversant "
                             "l'antiméridien non prise en charge : la découper en deux missions)")
        if (self.lat_max - self.lat_min) * (self.lon_max - self.lon_min) > 400:
            raise ValueError("Zone trop grande (plus de 400 degrés carrés) pour une mission")
        if self.min_depth_m > self.max_depth_m:
            raise ValueError("La profondeur minimale dépasse la profondeur maximale")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("La date de fin précède la date de début")
        return self


class NoteIn(BaseModel):
    note: str = Field(min_length=10, max_length=3000)


class ReviewIn(NoteIn):
    decision: str

    @field_validator("decision")
    @classmethod
    def _d(cls, v: str) -> str:
        if v not in ("approuver", "renvoyer"):
            raise ValueError("Décision attendue : approuver ou renvoyer")
        return v


class CheckIn(BaseModel):
    key: str
    note: str = Field(min_length=10, max_length=3000)
    reference: str | None = Field(default=None, max_length=500)

    @field_validator("key")
    @classmethod
    def _k(cls, v: str) -> str:
        if v not in CHECK_KEYS:
            raise ValueError("Contrôle inconnu")
        return v


def _name(db: Session, uid) -> str | None:
    u = db.get(User, uid) if uid else None
    return u.full_name if u else None


def _event(db: Session, m: Mission, action: str, user: User, **details) -> None:
    db.add(MissionEvent(mission_id=m.id, action=action, actor_id=user.id, details=details))


def _get(db: Session, mid: uuid.UUID) -> Mission:
    m = db.get(Mission, mid)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mission introuvable")
    return m


def _expect(m: Mission, *states: str) -> None:
    if m.status not in states:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Action impossible : la mission est « {STATUS_LABELS[m.status]} »")


def _checks_state(db: Session, m: Mission) -> list[dict]:
    rows = db.scalars(select(MissionCheck).where(MissionCheck.mission_id == m.id)
                      .order_by(MissionCheck.signed_at)).all()
    out = []
    for c in CHECKS:
        sigs = [r for r in rows if r.key == c["key"]]
        out.append({**c, "signed": bool(sigs), "signatures": [
            {"by": _name(db, r.signed_by), "at": r.signed_at.isoformat(), "note": r.note, "reference": r.reference}
            for r in sigs]})
    return out


def _view(db: Session, m: Mission) -> dict:
    run = db.get(Run, m.plan_run_id) if m.plan_run_id else None
    vehicle = db.get(Vehicle, m.vehicle_id) if m.vehicle_id else None
    taxa = [db.get(Taxon, uuid.UUID(t)) for t in m.target_taxon_ids or []]
    obs = [db.get(Observation, uuid.UUID(o)) for o in m.target_observation_ids or []]
    events = db.scalars(select(MissionEvent).where(MissionEvent.mission_id == m.id).order_by(MissionEvent.at)).all()
    minx, miny, maxx, maxy = to_shape(m.area).bounds
    return {
        "id": str(m.id), "ref": f"MIS-{m.number:04d}", "title": m.title, "objective": m.objective,
        "status": m.status, "status_label": STATUS_LABELS[m.status],
        "area": {"type": "Feature", "geometry": mapping(to_shape(m.area)), "properties": {}},
        "bbox": {"lon_min": minx, "lat_min": miny, "lon_max": maxx, "lat_max": maxy},
        "min_depth_m": m.min_depth_m, "max_depth_m": m.max_depth_m,
        "start_date": m.start_date, "end_date": m.end_date,
        "vehicle": {"id": str(vehicle.id), "name": vehicle.name, "status": vehicle.status,
                    "max_depth_m": vehicle.max_depth_m} if vehicle else None,
        "targets": [{"id": str(t.id), "name": t.scientific_name} for t in taxa if t],
        "target_observations": [{"id": str(o.id), "ref": f"OBS-{o.number:04d}", "title": o.title} for o in obs if o],
        "waypoints": m.waypoints, "waypoint_checks": waypoint_problems(m, vehicle),
        "analysis": ({"run_id": str(run.id), "at": run.started_at, "status": run.status,
                      "results": (run.outputs or {}).get("results"), "error": run.error} if run else None),
        "checks": _checks_state(db, m),
        "created_by": _name(db, m.created_by), "created_by_id": str(m.created_by) if m.created_by else None,
        "approved_by": _name(db, m.approved_by), "approved_at": m.approved_at, "report": m.report,
        "created_at": m.created_at, "updated_at": m.updated_at,
        "history": [{"action": e.action, "by": _name(db, e.actor_id), "at": e.at, "details": e.details}
                    for e in events],
    }


def _apply(db: Session, m: Mission, body: MissionIn) -> None:
    for tid in body.target_taxon_ids:
        if db.get(Taxon, tid) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Taxon {tid} introuvable")
    for oid in body.target_observation_ids:
        if db.get(Observation, oid) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Observation {oid} introuvable")
    if body.vehicle_id and db.get(Vehicle, body.vehicle_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Véhicule introuvable")
    m.title, m.objective = body.title.strip(), body.objective.strip()
    m.area = from_shape(box(body.lon_min, body.lat_min, body.lon_max, body.lat_max), srid=4326)
    m.min_depth_m, m.max_depth_m = body.min_depth_m, body.max_depth_m
    m.start_date, m.end_date, m.vehicle_id = body.start_date, body.end_date, body.vehicle_id
    m.target_taxon_ids = list(dict.fromkeys(str(t) for t in body.target_taxon_ids))
    m.target_observation_ids = list(dict.fromkeys(str(o) for o in body.target_observation_ids))
    m.waypoints = [w.model_dump() for w in body.waypoints]
    m.plan_run_id = None  # toute modification exige une nouvelle analyse


@router.get("/checks")
def checks_catalogue() -> list[dict]:
    return CHECKS


@router.post("", status_code=201)
def create(body: MissionIn, request: Request, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    m = Mission(created_by=user.id, status="brouillon")
    _apply(db, m, body)
    db.add(m)
    db.flush()
    _event(db, m, "creation", user)
    audit(db, "mission.create", actor=user, target=f"MIS-{m.number:04d}", request=request)
    db.commit()
    return _view(db, m)


@router.get("")
def list_missions(db: Session = Depends(get_db), user: User = Depends(members)) -> list[dict]:
    rows = db.scalars(select(Mission).order_by(Mission.number.desc()).limit(500)).all()
    return [{"id": str(m.id), "ref": f"MIS-{m.number:04d}", "title": m.title, "status": m.status,
             "status_label": STATUS_LABELS[m.status], "min_depth_m": m.min_depth_m, "max_depth_m": m.max_depth_m,
             "start_date": m.start_date, "created_by": _name(db, m.created_by),
             "area": {"type": "Feature", "geometry": mapping(to_shape(m.area)),
                      "properties": {"ref": f"MIS-{m.number:04d}"}}}
            for m in rows]


@router.get("/{mid}")
def detail(mid: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    return _view(db, _get(db, mid))


@router.put("/{mid}")
def update(mid: uuid.UUID, body: MissionIn, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    m = _get(db, mid)
    _expect(m, "brouillon")
    if m.created_by != user.id and user.role != Role.ADMIN.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul l'auteur modifie son brouillon")
    _apply(db, m, body)
    _event(db, m, "modification", user)
    db.commit()
    return _view(db, m)


@router.post("/{mid}/analyze")
def run_analysis(mid: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    m = _get(db, mid)
    with tracked_run(db, kind="missions.plan", title=f"Préparation MIS-{m.number:04d} : {m.title}",
                     params={"mission_id": str(m.id)}, user=user) as rec:
        res = analyze(db, rec, m)
        rec.set_outputs(results=res)
    m.plan_run_id = rec.run.id
    _event(db, m, "analyse", user, run_id=str(rec.run.id))
    db.commit()
    return _view(db, m)


@router.post("/{mid}/submit")
def submit(mid: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    m = _get(db, mid)
    _expect(m, "brouillon")
    if m.created_by != user.id and user.role != Role.ADMIN.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul l'auteur soumet sa mission")
    if not m.plan_run_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Lancez la préparation de la mission avant de la soumettre")
    if not m.waypoints:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Définissez au moins un point de passage")
    m.status = "soumise"
    _event(db, m, "soumission", user)
    db.commit()
    return _view(db, m)


@router.post("/{mid}/review")
def review(mid: uuid.UUID, body: ReviewIn, request: Request, db: Session = Depends(get_db),
           user: User = Depends(approvers)) -> dict:
    m = _get(db, mid)
    _expect(m, "soumise")
    if m.created_by == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Une mission est approuvée par une autre personne que son auteur")
    if body.decision == "approuver":
        m.status, m.approved_by, m.approved_at = "approuvee", user.id, datetime.now(UTC)
    else:
        m.status = "brouillon"
    _event(db, m, "approbation" if body.decision == "approuver" else "renvoi", user, note=body.note.strip())
    audit(db, f"mission.{body.decision}", actor=user, target=f"MIS-{m.number:04d}", request=request)
    db.commit()
    return _view(db, m)


@router.post("/{mid}/checks", status_code=201)
def sign_check(mid: uuid.UUID, body: CheckIn, db: Session = Depends(get_db), user: User = Depends(signers)) -> dict:
    m = _get(db, mid)
    _expect(m, "approuvee")
    if CHECK_KEYS[body.key]["critical"] and m.created_by == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Contrôle de sécurité : il doit être signé par une autre personne que l'auteur "
                            "de la mission")
    db.add(MissionCheck(mission_id=m.id, key=body.key, note=body.note.strip(), reference=body.reference,
                        signed_by=user.id))
    _event(db, m, "controle", user, controle=body.key)
    db.commit()
    return _view(db, m)


@router.post("/{mid}/ready")
def ready(mid: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(approvers)) -> dict:
    m = _get(db, mid)
    _expect(m, "approuvee")
    problems = [f"contrôle non signé : {c['label']}" for c in _checks_state(db, m) if not c["signed"]]
    v = db.get(Vehicle, m.vehicle_id) if m.vehicle_id else None
    if v is None:
        problems.append("aucun véhicule affecté")
    else:
        if v.status not in ("essais", "operationnel"):
            problems.append(f"véhicule au statut « {v.status} »")
        if v.max_depth_m is None or v.max_depth_m < m.max_depth_m:
            problems.append("profondeur certifiée du véhicule inconnue ou insuffisante")
        if not v.key_hash:
            problems.append("le véhicule n'a pas de clé de passerelle")
    blocking = [w for w in waypoint_problems(m, v) if any(not p.startswith("prélèvement") for p in w["problems"])]
    if blocking:
        problems.append(f"{len(blocking)} point(s) de passage invalide(s)")
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, {"message": "La mission n'est pas prête",
                                                                    "problems": problems})
    m.status = "prete"
    _event(db, m, "prete", user)
    db.commit()
    return _view(db, m)


@router.post("/{mid}/start")
def start(mid: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(approvers)) -> dict:
    m = _get(db, mid)
    _expect(m, "prete")
    busy = db.scalar(select(Mission).where(Mission.vehicle_id == m.vehicle_id, Mission.status == "en_cours"))
    if busy:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Le véhicule est déjà en mission (MIS-{busy.number:04d})")
    m.status = "en_cours"
    _event(db, m, "debut", user)
    db.commit()
    return _view(db, m)


@router.post("/{mid}/finish")
def finish(mid: uuid.UUID, body: NoteIn, db: Session = Depends(get_db), user: User = Depends(approvers)) -> dict:
    m = _get(db, mid)
    _expect(m, "en_cours")
    m.status, m.report = "terminee", body.note.strip()
    _event(db, m, "fin", user)
    db.commit()
    return _view(db, m)


@router.post("/{mid}/cancel")
def cancel(mid: uuid.UUID, body: NoteIn, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    m = _get(db, mid)
    _expect(m, "brouillon", "soumise", "approuvee", "prete", "en_cours")
    if m.created_by != user.id and user.role not in (Role.ADMIN.value, Role.CHERCHEUR.value):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seuls l'auteur, un chercheur ou un administrateur annulent")
    m.status = "annulee"
    _event(db, m, "annulation", user, note=body.note.strip())
    db.commit()
    return _view(db, m)
