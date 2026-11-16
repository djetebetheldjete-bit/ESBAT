"""Poste de pilotage de TAXONOMIA DEEP : caméras, instruments, médias reçus.

Les flux vidéo sont déclarés par l'équipe du véhicule (adresse HLS, MJPEG ou WebRTC WHEP servie depuis le navire
ou la station de surface). La plateforme ne fabrique aucune image : sans flux déclaré, la tuile le dit.
Sous l'eau, un véhicule autonome ne transmet pas de vidéo en direct (le modem acoustique ne porte que quelques
kilobits par seconde) : la vidéo en direct suppose un câble (mode ROV) ou le véhicule en surface ; sinon les
images arrivent après coup, par la passerelle, et sont conservées comme fichiers originaux.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from geoalchemy2.shape import from_shape, to_shape
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from shapely.geometry import Point
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, require_roles
from taxonomia.modules.accounts.models import Role, User
from taxonomia.modules.deep.models import CAMERA_PROTOCOLS, Command, Telemetry, Vehicle, VehicleMedia
from taxonomia.modules.deep.router import TelemetryIn, _active_mission, _telemetry_view, _vehicle, gateway_vehicle
from taxonomia.modules.files.models import StoredFile
from taxonomia.modules.files.router import store_upload

router = APIRouter(prefix="/deep", tags=["deep"])
members = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE, Role.ETUDIANT)
admins = require_roles(Role.ADMIN)

ONLINE = timedelta(seconds=60)
RECENT = timedelta(minutes=10)


class CameraIn(BaseModel):
    key: str = Field(min_length=2, max_length=40)
    label: str = Field(min_length=2, max_length=120)
    position: str | None = Field(default=None, max_length=120)  # avant, ventrale, bras…
    protocol: str = "aucun"
    url: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("key")
    @classmethod
    def _k(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z0-9_-]+", v):
            raise ValueError("Identifiant : minuscules, chiffres, tirets")
        return v

    @model_validator(mode="after")
    def _p(self):
        if self.protocol not in CAMERA_PROTOCOLS:
            raise ValueError("Protocole attendu : hls, mjpeg, whep ou aucun")
        if self.protocol != "aucun" and not (self.url or "").startswith("https://"):
            raise ValueError("Un flux doit avoir une adresse https:// (le navigateur bloque les flux non chiffrés)")
        if self.protocol == "aucun":
            self.url = None
        return self


class CamerasIn(BaseModel):
    cameras: list[CameraIn] = Field(max_length=8)


@router.put("/vehicles/{vid}/cameras")
def set_cameras(vid: uuid.UUID, body: CamerasIn, request: Request, db: Session = Depends(get_db),
                user: User = Depends(admins)) -> dict:
    v = _vehicle(db, vid)
    keys = [c.key for c in body.cameras]
    if len(set(keys)) != len(keys):
        raise HTTPException(422, "Deux caméras ont le même identifiant")
    before = v.cameras
    v.cameras = [c.model_dump() for c in body.cameras]
    audit(db, "vehicle.cameras", actor=user, target=v.name, request=request,
          details={"avant": before, "apres": v.cameras})
    db.commit()
    return {"cameras": v.cameras}


def _media_view(db: Session, m: VehicleMedia) -> dict:
    f = db.get(StoredFile, m.file_id)
    pt = to_shape(m.geom) if m.geom is not None else None
    return {"id": str(m.id), "file_id": str(m.file_id), "name": f.original_name if f else None,
            "kind": f.kind if f else None, "sha256": f.sha256 if f else None, "size": f.size if f else None,
            "camera_key": m.camera_key, "recorded_at": m.recorded_at, "received_at": m.received_at,
            "depth_m": m.depth_m, "lat": pt.y if pt else None, "lon": pt.x if pt else None,
            "position_source": m.position_source, "position_uncertainty_m": m.position_uncertainty_m,
            "mission_id": str(m.mission_id) if m.mission_id else None,
            "command_id": str(m.command_id) if m.command_id else None, "note": m.note}


@router.post("/gateway/media", status_code=201)
def receive_media(file: UploadFile = File(...), recorded_at: str = Form(...), camera_key: str | None = Form(None),
                  depth_m: float | None = Form(None), lat: float | None = Form(None), lon: float | None = Form(None),
                  position_source: str = Form("aucune"), position_uncertainty_m: float | None = Form(None),
                  command_id: uuid.UUID | None = Form(None), note: str | None = Form(None),
                  db: Session = Depends(get_db), v: Vehicle = Depends(gateway_vehicle)) -> dict:
    """Image ou vidéo envoyée par le véhicule. Mêmes règles de position que la télémétrie."""
    try:
        meta = TelemetryIn(recorded_at=recorded_at, depth_m=depth_m, lat=lat, lon=lon,
                           position_source=position_source, position_uncertainty_m=position_uncertainty_m)
    except ValidationError as exc:
        raise HTTPException(422, "; ".join(e["msg"] for e in exc.errors())) from exc
    if camera_key and camera_key not in {c["key"] for c in v.cameras or []}:
        raise HTTPException(422, "Caméra non déclarée pour ce véhicule")
    if command_id:
        c = db.get(Command, command_id)
        if c is None or c.vehicle_id != v.id:
            raise HTTPException(404, "Commande introuvable")
    f = store_upload(db, file, f"Média transmis par {v.name}", None, kinds=("image", "video"))
    mission = _active_mission(db, v)
    m = VehicleMedia(vehicle_id=v.id, mission_id=mission.id if mission else None, command_id=command_id,
                     file_id=f.id, camera_key=camera_key, recorded_at=meta.recorded_at, depth_m=meta.depth_m,
                     geom=from_shape(Point(meta.lon, meta.lat), srid=4326) if meta.lat is not None else None,
                     position_source=meta.position_source, position_uncertainty_m=meta.position_uncertainty_m,
                     note=(note or "").strip()[:2000] or None)
    db.add(m)
    v.last_seen_at = datetime.now(UTC)
    db.commit()
    return {"id": str(m.id), "file_id": str(f.id), "sha256": f.sha256}


@router.get("/media")
def list_media(vehicle_id: uuid.UUID, limit: int = 60, db: Session = Depends(get_db),
               user: User = Depends(members)) -> list[dict]:
    rows = db.scalars(select(VehicleMedia).where(VehicleMedia.vehicle_id == vehicle_id)
                      .order_by(VehicleMedia.recorded_at.desc()).limit(min(max(limit, 1), 500))).all()
    return [_media_view(db, m) for m in rows]


@router.get("/vehicles/{vid}/live")
def live(vid: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    """État courant pour le poste de pilotage : liaison, dernier message, commandes en attente."""
    v = _vehicle(db, vid)
    now = datetime.now(UTC)
    if v.last_seen_at is None:
        link = "jamais"
    elif now - v.last_seen_at <= ONLINE:
        link = "connecte"
    elif now - v.last_seen_at <= RECENT:
        link = "intermittent"
    else:
        link = "silencieux"
    last = db.scalar(select(Telemetry).where(Telemetry.vehicle_id == v.id).order_by(Telemetry.recorded_at.desc()))
    mission = _active_mission(db, v)
    pending = db.scalar(select(func.count(Command.id)).where(
        Command.vehicle_id == v.id, Command.status.in_(("en_attente_autorisation", "autorisee", "transmise")),
        Command.expires_at > now)) or 0
    return {"vehicle": {"id": str(v.id), "name": v.name, "status": v.status, "max_depth_m": v.max_depth_m,
                        "cameras": v.cameras or [], "has_key": bool(v.key_hash),
                        "arms": v.arms, "tethered": v.tethered},
            "link": link, "last_seen_at": v.last_seen_at, "server_time": now,
            "telemetry": _telemetry_view(last) if last else None,
            "mission": {"id": str(mission.id), "ref": f"MIS-{mission.number:04d}", "title": mission.title,
                        "waypoints": len(mission.waypoints or [])} if mission else None,
            "pending_commands": pending}
