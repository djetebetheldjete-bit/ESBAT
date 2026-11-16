"""API de TAXONOMIA DEEP : véhicules, passerelle (télémétrie et commandes), échantillons.

Passerelle : le véhicule s'authentifie avec sa clé (en-tête X-Vehicle-Key), envoie sa télémétrie et relève
les commandes autorisées. La plateforme n'envoie rien d'elle-même et n'exécute rien.

Règles de sécurité appliquées ici :
  - les commandes de capteurs (photo, vidéo, éclairage) et de navigation sont autorisées par le chercheur qui
    les demande ;
  - toute commande est demandée par un chercheur ou un administrateur, avec un motif écrit ;
  - une commande d'actionneur (prélèvement, bras) exige l'autorisation d'une seconde personne, distincte ;
  - une commande expire si elle n'est pas relevée à temps ; le véhicule peut toujours la refuser ;
  - hors information, une commande n'est acceptée que pendant une mission en cours affectée au véhicule ;
  - une position déclarée « GNSS » à plus d'un mètre de profondeur est refusée : le GNSS ne passe pas sous l'eau.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from geoalchemy2.shape import from_shape, to_shape
from pydantic import BaseModel, Field, field_validator, model_validator
from shapely.geometry import Point
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, require_roles
from taxonomia.modules.accounts.models import Role, User
from taxonomia.modules.deep.models import (
    CUSTODY_ACTIONS,
    POSITION_SOURCES,
    SAMPLE_KINDS,
    VEHICLE_STATUSES,
    Command,
    CommandEvent,
    Sample,
    SampleEvent,
    Telemetry,
    Vehicle,
)
from taxonomia.modules.missions.models import Mission
from taxonomia.modules.observations.models import Observation

router = APIRouter(prefix="/deep", tags=["deep"])
members = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE, Role.ETUDIANT)
operators = require_roles(Role.ADMIN, Role.CHERCHEUR)
admins = require_roles(Role.ADMIN)

GNSS_MAX_DEPTH_M = 1.0
EXPIRY = {"information": timedelta(minutes=30), "capteur": timedelta(minutes=30),
          "navigation": timedelta(minutes=30), "actionneur": timedelta(minutes=15)}
AFTER_AUTH_EXPIRY = timedelta(minutes=10)

# Catalogue fermé des commandes : (classe de sécurité, libellé, paramètres attendus {nom: (type, min, max)})
COMMANDS: dict[str, tuple[str, str, dict]] = {
    "etat": ("information", "Demander un rapport d'état", {}),
    "journal": ("information", "Demander l'envoi du journal de bord", {}),
    "prendre_photo": ("capteur", "Prendre une photo", {"camera": (int, 1, 8)}),
    "enregistrer_video": ("capteur", "Enregistrer une séquence vidéo",
                          {"camera": (int, 1, 8), "duree_s": (int, 5, 600)}),
    "eclairage": ("capteur", "Régler l'éclairage", {"niveau_pct": (int, 0, 100)}),
    "aller_au_point": ("navigation", "Rejoindre un point de passage de la mission", {"point": (int, 1, 200)}),
    "maintenir_position": ("navigation", "Maintenir la position", {"duree_min": (int, 1, 120)}),
    "remonter": ("navigation", "Interrompre la plongée et remonter en surface", {}),
    "filtrer_eau": ("actionneur", "Filtrer de l'eau pour l'ADN environnemental",
                    {"volume_l": (float, 0.1, 50.0), "filtre": (int, 1, 48)}),
    "deployer_bras": ("actionneur", "Déployer un bras robotisé", {"bras": (int, 1, 4)}),
    "replier_bras": ("actionneur", "Replier un bras robotisé en position de transport", {"bras": (int, 1, 4)}),
    "prelever_specimen": ("actionneur", "Saisir un spécimen avec un bras et le ranger",
                          {"bras": (int, 1, 4), "logement": (int, 1, 48)}),
}
STATUS_LABELS = {"en_attente_autorisation": "En attente d'une seconde autorisation", "autorisee": "Autorisée",
                 "transmise": "Relevée par le véhicule", "acquittee": "Exécutée selon le véhicule",
                 "refusee_par_vehicule": "Refusée par le véhicule", "annulee": "Annulée", "expiree": "Expirée"}


def _now() -> datetime:
    return datetime.now(UTC)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _name(db: Session, uid) -> str | None:
    u = db.get(User, uid) if uid else None
    return u.full_name if u else None


# ---------------------------------------------------------------- véhicules

class VehicleIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    status: str = "en_conception"
    max_depth_m: float | None = Field(default=None, gt=0, le=11000)
    endurance_h: float | None = Field(default=None, gt=0, le=10000)
    arms: int = Field(default=0, ge=0, le=4)
    tethered: bool = False
    sensors: list[str] = Field(default_factory=list, max_length=40)
    navigation: list[str] = Field(default_factory=list, max_length=20)
    notes: str | None = Field(default=None, max_length=5000)

    @field_validator("status")
    @classmethod
    def _s(cls, v: str) -> str:
        if v not in VEHICLE_STATUSES:
            raise ValueError("Statut attendu : en_conception, essais, operationnel ou retire")
        return v


def _vehicle_view(db: Session, v: Vehicle) -> dict:
    last = db.scalar(select(Telemetry).where(Telemetry.vehicle_id == v.id).order_by(Telemetry.recorded_at.desc()))
    mission = db.scalar(select(Mission).where(Mission.vehicle_id == v.id, Mission.status == "en_cours"))
    return {"id": str(v.id), "name": v.name, "status": v.status, "max_depth_m": v.max_depth_m,
            "endurance_h": v.endurance_h, "arms": v.arms, "tethered": v.tethered, "sensors": v.sensors,
            "navigation": v.navigation, "notes": v.notes,
            "cameras": v.cameras or [], "has_key": bool(v.key_hash), "key_created_at": v.key_created_at,
            "last_seen_at": v.last_seen_at,
            "active_mission": {"id": str(mission.id), "ref": f"MIS-{mission.number:04d}"} if mission else None,
            "last_telemetry": _telemetry_view(last) if last else None}


@router.get("/vehicles")
def list_vehicles(db: Session = Depends(get_db), user: User = Depends(members)) -> list[dict]:
    return [_vehicle_view(db, v) for v in db.scalars(select(Vehicle).order_by(Vehicle.name)).all()]


@router.post("/vehicles", status_code=201)
def create_vehicle(body: VehicleIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(admins)) -> dict:
    if db.scalar(select(Vehicle).where(Vehicle.name == body.name.strip())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Un véhicule porte déjà ce nom")
    v = Vehicle(**{**body.model_dump(), "name": body.name.strip()}, created_by=user.id)
    db.add(v)
    db.flush()
    audit(db, "vehicle.create", actor=user, target=v.name, request=request, details=body.model_dump())
    db.commit()
    return _vehicle_view(db, v)


@router.put("/vehicles/{vid}")
def update_vehicle(vid: uuid.UUID, body: VehicleIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(admins)) -> dict:
    v = _vehicle(db, vid)
    before = {k: getattr(v, k) for k in body.model_dump()}
    for k, val in body.model_dump().items():
        setattr(v, k, val.strip() if k == "name" else val)
    audit(db, "vehicle.update", actor=user, target=v.name, request=request,
          details={"avant": before, "apres": body.model_dump()})
    db.commit()
    return _vehicle_view(db, v)


@router.post("/vehicles/{vid}/key")
def new_key(vid: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(admins)) -> dict:
    """Crée (ou remplace) la clé de passerelle. Elle n'est montrée qu'une fois ; seule son empreinte est gardée."""
    v = _vehicle(db, vid)
    key = "txd_" + secrets.token_urlsafe(32)
    v.key_hash, v.key_created_at = _hash(key), _now()
    audit(db, "vehicle.key", actor=user, target=v.name, request=request)
    db.commit()
    return {"key": key, "note": "Copiez cette clé dans la configuration du véhicule : elle ne sera plus affichée."}


def _vehicle(db: Session, vid: uuid.UUID) -> Vehicle:
    v = db.get(Vehicle, vid)
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Véhicule introuvable")
    return v


def gateway_vehicle(x_vehicle_key: str | None = Header(default=None), db: Session = Depends(get_db)) -> Vehicle:
    if not x_vehicle_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clé de véhicule manquante")
    v = db.scalar(select(Vehicle).where(Vehicle.key_hash == _hash(x_vehicle_key)))
    if v is None or v.status == "retire":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clé de véhicule invalide")
    return v


def _active_mission(db: Session, v: Vehicle) -> Mission | None:
    return db.scalar(select(Mission).where(Mission.vehicle_id == v.id, Mission.status == "en_cours"))


# ---------------------------------------------------------------- télémétrie

class TelemetryIn(BaseModel):
    recorded_at: datetime
    depth_m: float | None = Field(default=None, ge=-5, le=11000)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    position_source: str = "aucune"
    position_uncertainty_m: float | None = Field(default=None, ge=0, le=100000)
    heading_deg: float | None = Field(default=None, ge=0, lt=360)
    battery_pct: float | None = Field(default=None, ge=0, le=100)
    temperature_c: float | None = Field(default=None, ge=-3, le=40)
    salinity_psu: float | None = Field(default=None, ge=0, le=45)
    state: str | None = Field(default=None, max_length=60)

    @field_validator("recorded_at")
    @classmethod
    def _tz(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("L'horodatage doit préciser son fuseau (UTC recommandé)")
        return v

    @model_validator(mode="after")
    def _position(self):
        if self.position_source not in POSITION_SOURCES:
            raise ValueError(f"Source de position inconnue ({', '.join(POSITION_SOURCES)})")
        has_pos = self.lat is not None and self.lon is not None
        if (self.lat is None) != (self.lon is None):
            raise ValueError("Latitude et longitude vont ensemble")
        if has_pos and self.position_source == "aucune":
            raise ValueError("Une position doit déclarer sa source")
        if not has_pos and self.position_source != "aucune":
            raise ValueError("Source de position déclarée sans position")
        if self.position_source == "gnss_surface" and (self.depth_m is None or self.depth_m > GNSS_MAX_DEPTH_M):
            raise ValueError("Position GNSS refusée : le signal ne passe pas sous l'eau (profondeur supérieure à "
                             f"{GNSS_MAX_DEPTH_M:g} m ou inconnue)")
        if has_pos and self.position_source != "gnss_surface" and self.position_uncertainty_m is None:
            raise ValueError("Une position estimée en plongée doit indiquer son incertitude (m)")
        return self


class TelemetryBatch(BaseModel):
    messages: list[dict] = Field(min_length=1, max_length=500)


def _telemetry_view(t: Telemetry) -> dict:
    pt = to_shape(t.geom) if t.geom is not None else None
    return {"id": t.id, "recorded_at": t.recorded_at, "received_at": t.received_at, "depth_m": t.depth_m,
            "lat": pt.y if pt else None, "lon": pt.x if pt else None, "position_source": t.position_source,
            "position_uncertainty_m": t.position_uncertainty_m, "heading_deg": t.heading_deg,
            "battery_pct": t.battery_pct, "temperature_c": t.temperature_c, "salinity_psu": t.salinity_psu,
            "state": t.state, "mission_id": str(t.mission_id) if t.mission_id else None}


@router.post("/gateway/telemetry")
def ingest(body: TelemetryBatch, db: Session = Depends(get_db), v: Vehicle = Depends(gateway_vehicle)) -> dict:
    """Chaque message est validé seul : les messages valides sont enregistrés, les autres renvoyés avec la raison
    (le véhicule garde son propre journal brut)."""
    mission = _active_mission(db, v)
    accepted, rejected = 0, []
    for i, raw in enumerate(body.messages):
        try:
            m = TelemetryIn.model_validate(raw)
        except ValueError as exc:
            rejected.append({"index": i, "reason": "; ".join(e["msg"] for e in exc.errors())
                             if hasattr(exc, "errors") else str(exc)})
            continue
        if m.recorded_at > _now() + timedelta(minutes=5):
            rejected.append({"index": i, "reason": "Horodatage dans le futur : horloge du véhicule à vérifier"})
            continue
        geom = from_shape(Point(m.lon, m.lat), srid=4326) if m.lat is not None else None
        db.add(Telemetry(vehicle_id=v.id, mission_id=mission.id if mission else None, recorded_at=m.recorded_at,
                         depth_m=m.depth_m, geom=geom, position_source=m.position_source,
                         position_uncertainty_m=m.position_uncertainty_m, heading_deg=m.heading_deg,
                         battery_pct=m.battery_pct, temperature_c=m.temperature_c, salinity_psu=m.salinity_psu,
                         state=m.state, raw=raw))
        accepted += 1
    v.last_seen_at = _now()
    db.commit()
    return {"accepted": accepted, "rejected": rejected, "mission": f"MIS-{mission.number:04d}" if mission else None}


@router.get("/telemetry")
def telemetry(vehicle_id: uuid.UUID, mission_id: uuid.UUID | None = None, limit: int = 500,
              db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    stmt = select(Telemetry).where(Telemetry.vehicle_id == vehicle_id)
    if mission_id:
        stmt = stmt.where(Telemetry.mission_id == mission_id)
    rows = db.scalars(stmt.order_by(Telemetry.recorded_at.desc()).limit(min(max(limit, 1), 2000))).all()
    return {"items": [_telemetry_view(t) for t in rows],
            "note": "Valeurs transmises par le véhicule, enregistrées telles quelles avec la source de "
                    "chaque position."}


# ---------------------------------------------------------------- commandes

class CommandIn(BaseModel):
    vehicle_id: uuid.UUID
    kind: str
    params: dict = Field(default_factory=dict)
    reason: str = Field(min_length=10, max_length=2000)

    @field_validator("kind")
    @classmethod
    def _k(cls, v: str) -> str:
        if v not in COMMANDS:
            raise ValueError("Commande inconnue")
        return v


class AnswerIn(BaseModel):
    outcome: str
    response: str = Field(min_length=1, max_length=2000)

    @field_validator("outcome")
    @classmethod
    def _o(cls, v: str) -> str:
        if v not in ("acquittee", "refusee_par_vehicule"):
            raise ValueError("Réponse attendue : acquittee ou refusee_par_vehicule")
        return v


def _check_params(kind: str, params: dict, mission: Mission | None, vehicle: Vehicle | None = None) -> dict:
    spec = COMMANDS[kind][2]
    extra = set(params) - set(spec)
    if extra:
        raise HTTPException(422, f"Paramètres inattendus : {', '.join(sorted(extra))}")
    out = {}
    for name, (typ, lo, hi) in spec.items():
        if name not in params:
            raise HTTPException(422, f"Paramètre manquant : {name}")
        try:
            val = typ(params[name])
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, f"Paramètre {name} invalide") from exc
        if not lo <= val <= hi:
            raise HTTPException(422, f"Paramètre {name} hors limites ({lo} à {hi})")
        out[name] = val
    if kind == "aller_au_point" and mission and out["point"] > len(mission.waypoints or []):
        raise HTTPException(422, "Ce point de passage n'existe pas dans la mission")
    if "camera" in out and vehicle is not None and out["camera"] > len(vehicle.cameras or []):
        raise HTTPException(422, "Cette caméra n'est pas déclarée pour ce véhicule")
    if "bras" in out and vehicle is not None and out["bras"] > (vehicle.arms or 0):
        raise HTTPException(422, f"Ce véhicule déclare {vehicle.arms or 0} bras robotisé(s)")
    return out


def _effective(c: Command) -> str:
    if c.status in ("en_attente_autorisation", "autorisee") and c.expires_at < _now():
        return "expiree"
    return c.status


def _command_view(db: Session, c: Command) -> dict:
    st = _effective(c)
    v = db.get(Vehicle, c.vehicle_id)
    m = db.get(Mission, c.mission_id) if c.mission_id else None
    events = db.scalars(select(CommandEvent).where(CommandEvent.command_id == c.id).order_by(CommandEvent.at)).all()
    return {"id": str(c.id), "ref": f"CMD-{c.number:05d}", "kind": c.kind, "label": COMMANDS[c.kind][1],
            "safety_class": c.safety_class, "params": c.params, "reason": c.reason, "status": st,
            "status_label": STATUS_LABELS[st], "vehicle": v.name if v else None,
            "mission": f"MIS-{m.number:04d}" if m else None, "requested_by": _name(db, c.requested_by),
            "requested_by_id": str(c.requested_by) if c.requested_by else None,
            "authorized_by": _name(db, c.authorized_by), "authorized_at": c.authorized_at,
            "expires_at": c.expires_at, "transmitted_at": c.transmitted_at, "answered_at": c.answered_at,
            "vehicle_response": c.vehicle_response, "created_at": c.created_at,
            "history": [{"action": e.action, "by": _name(db, e.actor_id) or ("véhicule" if e.vehicle_id else None),
                         "at": e.at, "details": e.details} for e in events]}


@router.get("/commands/catalogue")
def catalogue() -> list[dict]:
    return [{"kind": k, "safety_class": c, "label": label,
             "params": {n: {"type": t.__name__, "min": lo, "max": hi} for n, (t, lo, hi) in spec.items()}}
            for k, (c, label, spec) in COMMANDS.items()]


@router.post("/commands", status_code=201)
def request_command(body: CommandIn, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(operators)) -> dict:
    v = _vehicle(db, body.vehicle_id)
    if not v.key_hash or v.status not in ("essais", "operationnel"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce véhicule ne peut pas recevoir de commandes "
                                                      "(statut ou clé de passerelle)")
    klass = COMMANDS[body.kind][0]
    mission = _active_mission(db, v)
    if klass != "information" and mission is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucune mission en cours pour ce véhicule : seules les "
                                                      "demandes d'information sont possibles")
    params = _check_params(body.kind, body.params, mission, v)
    now = _now()
    c = Command(vehicle_id=v.id, mission_id=mission.id if mission else None, kind=body.kind, safety_class=klass,
                params=params, reason=body.reason.strip(), requested_by=user.id, expires_at=now + EXPIRY[klass])
    if klass == "actionneur":
        c.status = "en_attente_autorisation"
    else:
        c.status, c.authorized_by, c.authorized_at = "autorisee", user.id, now
    db.add(c)
    db.flush()
    db.add(CommandEvent(command_id=c.id, action="demande", actor_id=user.id, details={"params": params}))
    if c.status == "autorisee":
        db.add(CommandEvent(command_id=c.id, action="autorisation", actor_id=user.id, details={}))
    audit(db, "command.request", actor=user, target=f"CMD-{c.number:05d}", request=request,
          details={"kind": c.kind, "vehicle": v.name})
    db.commit()
    return _command_view(db, c)


@router.post("/commands/{cid}/authorize")
def authorize(cid: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(operators)) -> dict:
    c = _command(db, cid)
    if _effective(c) != "en_attente_autorisation":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Commande « {STATUS_LABELS[_effective(c)]} »")
    if c.requested_by == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Une commande d'actionneur est autorisée par une seconde "
                                                       "personne, distincte du demandeur")
    v = db.get(Vehicle, c.vehicle_id)
    mission = _active_mission(db, v)
    if mission is None or mission.id != c.mission_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "La mission de cette commande n'est plus en cours")
    now = _now()
    c.status, c.authorized_by, c.authorized_at = "autorisee", user.id, now
    c.expires_at = now + AFTER_AUTH_EXPIRY
    db.add(CommandEvent(command_id=c.id, action="autorisation", actor_id=user.id, details={}))
    audit(db, "command.authorize", actor=user, target=f"CMD-{c.number:05d}", request=request)
    db.commit()
    return _command_view(db, c)


@router.post("/commands/{cid}/cancel")
def cancel_command(cid: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(operators)) -> dict:
    c = _command(db, cid)
    if _effective(c) not in ("en_attente_autorisation", "autorisee"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Seule une commande pas encore relevée peut être annulée")
    c.status = "annulee"
    db.add(CommandEvent(command_id=c.id, action="annulation", actor_id=user.id, details={}))
    db.commit()
    return _command_view(db, c)


@router.get("/commands")
def list_commands(vehicle_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                  user: User = Depends(members)) -> list[dict]:
    stmt = select(Command)
    if vehicle_id:
        stmt = stmt.where(Command.vehicle_id == vehicle_id)
    return [_command_view(db, c) for c in db.scalars(stmt.order_by(Command.number.desc()).limit(300)).all()]


def _command(db: Session, cid: uuid.UUID) -> Command:
    c = db.get(Command, cid)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commande introuvable")
    return c


@router.get("/gateway/commands")
def pull(db: Session = Depends(get_db), v: Vehicle = Depends(gateway_vehicle)) -> dict:
    """Le véhicule relève les commandes autorisées et non expirées ; elles passent à « transmise »."""
    now = _now()
    rows = db.scalars(select(Command).where(Command.vehicle_id == v.id, Command.status == "autorisee",
                                            Command.expires_at > now).order_by(Command.number)).all()
    out = []
    for c in rows:
        c.status, c.transmitted_at = "transmise", now
        db.add(CommandEvent(command_id=c.id, action="releve", vehicle_id=v.id, details={}))
        out.append({"id": str(c.id), "ref": f"CMD-{c.number:05d}", "kind": c.kind, "safety_class": c.safety_class,
                    "params": c.params, "authorized_by": _name(db, c.authorized_by),
                    "expires_at": c.expires_at.isoformat()})
    v.last_seen_at = now
    db.commit()
    return {"commands": out, "server_time": now.isoformat()}


@router.post("/gateway/commands/{cid}/answer")
def answer(cid: uuid.UUID, body: AnswerIn, db: Session = Depends(get_db),
           v: Vehicle = Depends(gateway_vehicle)) -> dict:
    c = _command(db, cid)
    if c.vehicle_id != v.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commande introuvable")
    if c.status != "transmise":
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette commande n'attend pas de réponse")
    c.status, c.answered_at, c.vehicle_response = body.outcome, _now(), body.response
    db.add(CommandEvent(command_id=c.id, action=body.outcome, vehicle_id=v.id, details={"response": body.response}))
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- échantillons

class SampleIn(BaseModel):
    label: str = Field(min_length=2, max_length=120)
    kind: str
    collected_at: datetime
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    position_source: str = "aucune"
    depth_m: float | None = Field(default=None, ge=0, le=11000)
    collector: str = Field(min_length=2, max_length=200)
    preservation: str | None = Field(default=None, max_length=200)
    volume_ml: float | None = Field(default=None, gt=0, le=1_000_000)
    permit_reference: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=5000)
    mission_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None
    observation_id: uuid.UUID | None = None
    holder: str = Field(min_length=2, max_length=200)
    location: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _v(self):
        if self.kind not in SAMPLE_KINDS:
            raise ValueError(f"Type attendu : {', '.join(SAMPLE_KINDS)}")
        if self.position_source not in POSITION_SOURCES:
            raise ValueError("Source de position inconnue")
        if (self.lat is None) != (self.lon is None):
            raise ValueError("Latitude et longitude vont ensemble")
        if (self.lat is not None) == (self.position_source == "aucune"):
            raise ValueError("Une position doit déclarer sa source, et une source doit accompagner une position")
        if self.collected_at.tzinfo is None:
            raise ValueError("L'heure de collecte doit préciser son fuseau")
        if self.collected_at > datetime.now(UTC) + timedelta(minutes=5):
            raise ValueError("La collecte ne peut pas être dans le futur")
        return self


class CustodyIn(BaseModel):
    action: str
    holder: str = Field(min_length=2, max_length=200)
    location: str | None = Field(default=None, max_length=300)
    note: str | None = Field(default=None, max_length=3000)
    occurred_at: datetime

    @model_validator(mode="after")
    def _v(self):
        if self.action not in CUSTODY_ACTIONS or self.action == "collecte":
            raise ValueError("Action attendue : transfert, reception_laboratoire, sous_echantillon, analyse, "
                             "stockage ou destruction")
        if self.occurred_at.tzinfo is None:
            raise ValueError("L'heure doit préciser son fuseau")
        return self


def _sample_view(db: Session, s: Sample, full: bool = False) -> dict:
    pt = to_shape(s.geom) if s.geom is not None else None
    m = db.get(Mission, s.mission_id) if s.mission_id else None
    events = db.scalars(select(SampleEvent).where(SampleEvent.sample_id == s.id).order_by(
        SampleEvent.occurred_at, SampleEvent.recorded_at)).all()
    last = events[-1] if events else None
    out = {"id": str(s.id), "ref": f"SMP-{s.number:05d}", "label": s.label, "kind": s.kind,
           "collected_at": s.collected_at, "lat": pt.y if pt else None, "lon": pt.x if pt else None,
           "position_source": s.position_source, "depth_m": s.depth_m, "collector": s.collector,
           "mission": {"id": str(m.id), "ref": f"MIS-{m.number:04d}"} if m else None,
           "holder": last.holder if last else None, "last_action": last.action if last else None,
           "destroyed": any(e.action == "destruction" for e in events)}
    if full:
        v = db.get(Vehicle, s.vehicle_id) if s.vehicle_id else None
        o = db.get(Observation, s.observation_id) if s.observation_id else None
        out.update({"preservation": s.preservation, "volume_ml": s.volume_ml, "permit_reference": s.permit_reference,
                    "notes": s.notes, "vehicle": v.name if v else None,
                    "observation": {"id": str(o.id), "ref": f"OBS-{o.number:04d}"} if o else None,
                    "created_by": _name(db, s.created_by),
                    "custody": [{"action": e.action, "holder": e.holder, "location": e.location, "note": e.note,
                                 "occurred_at": e.occurred_at, "recorded_by": _name(db, e.recorded_by),
                                 "recorded_at": e.recorded_at} for e in events]})
    return out


@router.post("/samples", status_code=201)
def create_sample(body: SampleIn, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(members)) -> dict:
    if db.scalar(select(Sample).where(Sample.label == body.label.strip())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette étiquette est déjà enregistrée")
    for model, val, what in ((Mission, body.mission_id, "Mission"), (Vehicle, body.vehicle_id, "Véhicule"),
                             (Observation, body.observation_id, "Observation")):
        if val and db.get(model, val) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{what} introuvable")
    data = body.model_dump(exclude={"lat", "lon", "holder", "location"})
    s = Sample(**{**data, "label": body.label.strip()}, created_by=user.id,
               geom=from_shape(Point(body.lon, body.lat), srid=4326) if body.lat is not None else None)
    db.add(s)
    db.flush()
    db.add(SampleEvent(sample_id=s.id, action="collecte", holder=body.holder.strip(), location=body.location,
                       occurred_at=body.collected_at, recorded_by=user.id, note=None))
    audit(db, "sample.create", actor=user, target=f"SMP-{s.number:05d}", request=request)
    db.commit()
    return _sample_view(db, s, full=True)


@router.get("/samples")
def list_samples(mission_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                 user: User = Depends(members)) -> list[dict]:
    stmt = select(Sample)
    if mission_id:
        stmt = stmt.where(Sample.mission_id == mission_id)
    return [_sample_view(db, s) for s in db.scalars(stmt.order_by(Sample.number.desc()).limit(500)).all()]


@router.get("/samples/{sid}")
def get_sample(sid: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    s = db.get(Sample, sid)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Échantillon introuvable")
    return _sample_view(db, s, full=True)


@router.post("/samples/{sid}/custody", status_code=201)
def add_custody(sid: uuid.UUID, body: CustodyIn, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    s = db.get(Sample, sid)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Échantillon introuvable")
    last = db.scalar(select(func.max(SampleEvent.occurred_at)).where(SampleEvent.sample_id == s.id))
    if db.scalar(select(SampleEvent).where(SampleEvent.sample_id == s.id, SampleEvent.action == "destruction")):
        raise HTTPException(status.HTTP_409_CONFLICT, "Échantillon détruit : la chaîne de conservation est close")
    if last and body.occurred_at < last:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Cette opération est antérieure à la dernière "
                                                                   "enregistrée : vérifiez la date")
    db.add(SampleEvent(sample_id=s.id, action=body.action, holder=body.holder.strip(), location=body.location,
                       note=body.note, occurred_at=body.occurred_at, recorded_by=user.id))
    db.commit()
    return _sample_view(db, s, full=True)
