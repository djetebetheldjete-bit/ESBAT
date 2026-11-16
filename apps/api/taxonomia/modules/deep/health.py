"""Santé du véhicule : rapports transmis par le véhicule, seuils fixés par son équipe, alertes acquittées.

Le niveau d'une mesure vient de deux sources, et le plus grave l'emporte :
  - le niveau déclaré par le véhicule lui-même (ok, attention, alarme, défaut) ;
  - les seuils fixés dans la plateforme, chacun avec sa justification (fiche technique, essai).
Sans l'un ni l'autre, la mesure est affichée « non évaluée » : la plateforme n'invente pas de seuil.
Une mesure qui n'est plus transmise depuis 10 minutes est signalée comme ancienne.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, require_roles
from taxonomia.modules.accounts.models import Role, User
from taxonomia.modules.deep.models import (
    HEALTH_LEVELS,
    HEALTH_SUBSYSTEMS,
    HealthAck,
    HealthAlert,
    HealthLimit,
    HealthReport,
    Vehicle,
)
from taxonomia.modules.deep.router import _active_mission, _vehicle, gateway_vehicle

router = APIRouter(prefix="/deep", tags=["deep"])
members = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE, Role.ETUDIANT)
operators = require_roles(Role.ADMIN, Role.CHERCHEUR)
admins = require_roles(Role.ADMIN)

STALE = timedelta(minutes=10)
RANK = {lvl: i for i, lvl in enumerate(HEALTH_LEVELS)}
SUBSYSTEM_LABELS = {"energie": "Énergie", "propulsion": "Propulsion", "etancheite": "Étanchéité",
                    "navigation": "Navigation", "communications": "Communications",
                    "securite": "Sécurité indépendante", "capteurs": "Capteurs et caméras",
                    "prelevement": "Prélèvement", "calculateur": "Calculateur", "autre": "Autre"}


class MeasurementIn(BaseModel):
    subsystem: str
    name: str = Field(min_length=1, max_length=80)
    value: float | None = None
    unit: str | None = Field(default=None, max_length=20)
    status: str | None = None
    text: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _v(self):
        if self.subsystem not in HEALTH_SUBSYSTEMS:
            raise ValueError(f"Sous-système inconnu ({', '.join(HEALTH_SUBSYSTEMS)})")
        if self.status is not None and self.status not in HEALTH_LEVELS:
            raise ValueError("Niveau attendu : ok, attention, alarme ou defaut")
        if self.value is None and self.status is None and not self.text:
            raise ValueError("Une mesure porte une valeur, un niveau ou un texte")
        return self


class HealthIn(BaseModel):
    recorded_at: datetime
    measurements: list[MeasurementIn] = Field(min_length=1, max_length=300)

    @field_validator("recorded_at")
    @classmethod
    def _tz(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("L'horodatage doit préciser son fuseau")
        if v > datetime.now(UTC) + timedelta(minutes=5):
            raise ValueError("Horodatage dans le futur : horloge du véhicule à vérifier")
        return v


class LimitIn(BaseModel):
    subsystem: str
    name: str = Field(min_length=1, max_length=80)
    unit: str | None = Field(default=None, max_length=20)
    warn_low: float | None = None
    warn_high: float | None = None
    alarm_low: float | None = None
    alarm_high: float | None = None
    justification: str = Field(min_length=10, max_length=2000)

    @model_validator(mode="after")
    def _v(self):
        if self.subsystem not in HEALTH_SUBSYSTEMS:
            raise ValueError("Sous-système inconnu")
        if all(x is None for x in (self.warn_low, self.warn_high, self.alarm_low, self.alarm_high)):
            raise ValueError("Indiquez au moins un seuil")
        if self.alarm_low is not None and self.warn_low is not None and self.alarm_low > self.warn_low:
            raise ValueError("Le seuil bas d'alarme doit être inférieur au seuil bas d'attention")
        if self.alarm_high is not None and self.warn_high is not None and self.alarm_high < self.warn_high:
            raise ValueError("Le seuil haut d'alarme doit être supérieur au seuil haut d'attention")
        return self


class AckIn(BaseModel):
    note: str = Field(min_length=10, max_length=2000)


def _key(subsystem: str, name: str) -> str:
    return f"{subsystem}/{name}"


def evaluate(m: dict, limit: HealthLimit | None) -> tuple[str | None, str]:
    """Niveau et explication d'une mesure (None : non évaluée)."""
    levels, why = [], []
    if m.get("status"):
        levels.append(m["status"])
        why.append(f"déclaré « {m['status']} » par le véhicule")
    v = m.get("value")
    if limit and v is not None:
        below = lambda x: x is not None and v < x  # noqa: E731
        above = lambda x: x is not None and v > x  # noqa: E731
        if below(limit.alarm_low) or above(limit.alarm_high):
            levels.append("alarme")
            why.append("hors des seuils d'alarme")
        elif below(limit.warn_low) or above(limit.warn_high):
            levels.append("attention")
            why.append("hors des seuils d'attention")
        else:
            levels.append("ok")
            why.append("dans les seuils")
    if not levels:
        return None, "aucun niveau déclaré ni seuil fixé"
    return max(levels, key=RANK.get), " ; ".join(why)


def _limits(db: Session, vid: uuid.UUID) -> dict[str, HealthLimit]:
    rows = db.scalars(select(HealthLimit).where(HealthLimit.vehicle_id == vid))
    return {_key(lm.subsystem, lm.name): lm for lm in rows}


def _current_levels(db: Session, vid: uuid.UUID) -> dict[str, str]:
    """Dernier niveau connu de chaque mesure, d'après le journal des alertes."""
    out: dict[str, str] = {}
    for a in db.scalars(select(HealthAlert).where(HealthAlert.vehicle_id == vid).order_by(HealthAlert.at)):
        out[_key(a.subsystem, a.name)] = a.level
    return out


@router.post("/gateway/health")
def receive_health(body: HealthIn, db: Session = Depends(get_db), v: Vehicle = Depends(gateway_vehicle)) -> dict:
    mission = _active_mission(db, v)
    raw = [m.model_dump() for m in body.measurements]
    rep = HealthReport(vehicle_id=v.id, mission_id=mission.id if mission else None, recorded_at=body.recorded_at,
                       measurements=raw)
    db.add(rep)
    db.flush()
    limits, current = _limits(db, v.id), _current_levels(db, v.id)
    alerts = 0
    for m in raw:
        k = _key(m["subsystem"], m["name"])
        level, why = evaluate(m, limits.get(k))
        if level is None:
            continue
        prev = current.get(k)
        if level != prev and not (level == "ok" and prev is None):
            db.add(HealthAlert(vehicle_id=v.id, report_id=rep.id, subsystem=m["subsystem"], name=m["name"],
                               level=level, previous_level=prev, value=m.get("value"), reason=why,
                               at=body.recorded_at))
            current[k] = level
            alerts += level != "ok"
    v.last_seen_at = datetime.now(UTC)
    db.commit()
    return {"report_id": rep.id, "alerts": alerts}


def _name(db: Session, uid) -> str | None:
    u = db.get(User, uid) if uid else None
    return u.full_name if u else None


@router.get("/vehicles/{vid}/health")
def health(vid: uuid.UUID, history: int = 60, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    v = _vehicle(db, vid)
    now = datetime.now(UTC)
    reports = db.scalars(select(HealthReport).where(HealthReport.vehicle_id == v.id)
                         .order_by(HealthReport.recorded_at.desc()).limit(min(max(history, 1), 500))).all()
    limits = _limits(db, v.id)
    latest: dict[str, dict] = {}
    series: dict[str, list] = {}
    for r in reversed(reports):  # du plus ancien au plus récent
        for m in r.measurements:
            k = _key(m["subsystem"], m["name"])
            latest[k] = {**m, "recorded_at": r.recorded_at}
            if m.get("value") is not None:
                series.setdefault(k, []).append([r.recorded_at.isoformat(), m["value"]])
    subsystems: dict[str, dict] = {}
    for k, m in sorted(latest.items()):
        level, why = evaluate(m, limits.get(k))
        stale = now - m["recorded_at"] > STALE
        lm = limits.get(k)
        sub = subsystems.setdefault(m["subsystem"], {"key": m["subsystem"], "label": SUBSYSTEM_LABELS[m["subsystem"]],
                                                     "level": None, "measurements": []})
        sub["measurements"].append({
            "name": m["name"], "value": m.get("value"), "unit": m.get("unit") or (lm.unit if lm else None),
            "text": m.get("text"), "level": level, "reason": why, "stale": stale, "recorded_at": m["recorded_at"],
            "series": series.get(k, [])[-60:],
            "limits": {"warn_low": lm.warn_low, "warn_high": lm.warn_high, "alarm_low": lm.alarm_low,
                       "alarm_high": lm.alarm_high, "justification": lm.justification} if lm else None})
        if level and (sub["level"] is None or RANK[level] > RANK[sub["level"]]):
            sub["level"] = level
    levels = [s["level"] for s in subsystems.values() if s["level"]]
    alerts = db.scalars(select(HealthAlert).where(HealthAlert.vehicle_id == v.id)
                        .order_by(HealthAlert.at.desc()).limit(100)).all()
    acks = {a.alert_id: a for a in db.scalars(select(HealthAck).where(HealthAck.alert_id.in_([x.id for x in alerts])))}
    last = reports[0] if reports else None
    return {
        "vehicle": {"id": str(v.id), "name": v.name, "status": v.status},
        "last_report_at": last.recorded_at if last else None,
        "stale": bool(last and now - last.recorded_at > STALE),
        "overall": max(levels, key=RANK.get) if levels else None,
        "subsystems": [subsystems[s] for s in HEALTH_SUBSYSTEMS if s in subsystems],
        "missing_subsystems": [SUBSYSTEM_LABELS[s] for s in HEALTH_SUBSYSTEMS if s not in subsystems and s != "autre"],
        "alerts": [{"id": str(a.id), "subsystem": SUBSYSTEM_LABELS[a.subsystem], "name": a.name, "level": a.level,
                    "previous_level": a.previous_level, "value": a.value, "reason": a.reason, "at": a.at,
                    "ack": {"by": _name(db, acks[a.id].by), "at": acks[a.id].at, "note": acks[a.id].note}
                    if a.id in acks else None} for a in alerts],
        "limits": [{"id": str(lm.id), "subsystem": lm.subsystem, "name": lm.name, "unit": lm.unit,
                    "warn_low": lm.warn_low, "warn_high": lm.warn_high, "alarm_low": lm.alarm_low,
                    "alarm_high": lm.alarm_high, "justification": lm.justification, "set_by": _name(db, lm.set_by),
                    "set_at": lm.set_at} for lm in limits.values()],
    }


@router.put("/vehicles/{vid}/health/limits")
def set_limit(vid: uuid.UUID, body: LimitIn, request: Request, db: Session = Depends(get_db),
              user: User = Depends(admins)) -> dict:
    v = _vehicle(db, vid)
    lm = db.scalar(select(HealthLimit).where(HealthLimit.vehicle_id == v.id, HealthLimit.subsystem == body.subsystem,
                                             HealthLimit.name == body.name))
    before = None
    if lm is None:
        lm = HealthLimit(vehicle_id=v.id, subsystem=body.subsystem, name=body.name)
        db.add(lm)
    else:
        before = {k: getattr(lm, k) for k in ("warn_low", "warn_high", "alarm_low", "alarm_high", "justification")}
    for k in ("unit", "warn_low", "warn_high", "alarm_low", "alarm_high", "justification"):
        setattr(lm, k, getattr(body, k))
    lm.set_by, lm.set_at = user.id, datetime.now(UTC)
    audit(db, "health.limit", actor=user, target=f"{v.name} {body.subsystem}/{body.name}", request=request,
          details={"avant": before, "apres": body.model_dump()})
    db.commit()
    return {"ok": True}


@router.post("/health/alerts/{aid}/ack", status_code=201)
def acknowledge(aid: uuid.UUID, body: AckIn, db: Session = Depends(get_db), user: User = Depends(operators)) -> dict:
    a = db.get(HealthAlert, aid)
    if a is None:
        raise HTTPException(404, "Alerte introuvable")
    if db.scalar(select(HealthAck).where(HealthAck.alert_id == a.id)):
        raise HTTPException(409, "Alerte déjà prise en compte")
    db.add(HealthAck(alert_id=a.id, note=body.note.strip(), by=user.id))
    db.commit()
    return {"ok": True}


