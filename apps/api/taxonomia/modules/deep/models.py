"""TAXONOMIA DEEP : véhicules, passerelle (télémétrie, commandes) et échantillons.

La plateforme ne pilote jamais un véhicule directement : elle dépose des commandes autorisées par des
humains dans une boîte aux lettres que le véhicule vient relever. Le véhicule reste libre de refuser une
commande, et son système de sécurité indépendant (largage du lest, remontée, arrêt des actionneurs) ne
dépend pas de la plateforme.
"""

import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Sequence,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from taxonomia.core.db import Base

VEHICLE_STATUSES = ("en_conception", "essais", "operationnel", "retire")
POSITION_SOURCES = ("gnss_surface", "usbl", "lbl", "inertielle_dvl", "estime", "aucune")
SAFETY_CLASSES = ("information", "capteur", "navigation", "actionneur")
CAMERA_PROTOCOLS = ("hls", "mjpeg", "whep", "aucun")
COMMAND_STATUSES = ("en_attente_autorisation", "autorisee", "transmise", "acquittee", "refusee_par_vehicule",
                    "annulee")
SAMPLE_KINDS = ("adne_filtre", "eau", "tissu", "specimen", "sediment")
CUSTODY_ACTIONS = ("collecte", "transfert", "reception_laboratoire", "sous_echantillon", "analyse", "stockage",
                   "destruction")
CMD_SEQ = Sequence("command_number_seq")
SAMPLE_SEQ = Sequence("sample_number_seq")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (CheckConstraint(_in("status", VEHICLE_STATUSES), name="ck_vehicles_status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="en_conception")
    max_depth_m: Mapped[float | None] = mapped_column(Float)  # profondeur certifiée, pas visée
    endurance_h: Mapped[float | None] = mapped_column(Float)
    arms: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # bras robotisés installés
    tethered: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # câble (mode ROV)
    sensors: Mapped[list] = mapped_column(JSONB, default=list)
    navigation: Mapped[list] = mapped_column(JSONB, default=list)
    # [{key, label, position, protocol, url, notes}] : flux déclarés par l'équipe du véhicule, jamais inventés
    cameras: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    notes: Mapped[str | None] = mapped_column(Text)
    key_hash: Mapped[str | None] = mapped_column(String(64), unique=True)  # SHA-256 de la clé de passerelle
    key_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Telemetry(Base):
    """Message reçu d'un véhicule, conservé tel quel (champ raw) avec les valeurs lues."""

    __tablename__ = "telemetry"
    __table_args__ = (CheckConstraint(_in("position_source", POSITION_SOURCES), name="ck_telemetry_position"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id", ondelete="RESTRICT"), index=True)
    mission_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("missions.id", ondelete="SET NULL"), index=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # horloge du véhicule
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    depth_m: Mapped[float | None] = mapped_column(Float)
    geom = mapped_column(Geometry("POINT", srid=4326), nullable=True)
    position_source: Mapped[str] = mapped_column(String(20), default="aucune")
    position_uncertainty_m: Mapped[float | None] = mapped_column(Float)
    heading_deg: Mapped[float | None] = mapped_column(Float)
    battery_pct: Mapped[float | None] = mapped_column(Float)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    salinity_psu: Mapped[float | None] = mapped_column(Float)
    state: Mapped[str | None] = mapped_column(String(60))  # état déclaré par le véhicule
    raw: Mapped[dict] = mapped_column(JSONB)


class Command(Base):
    __tablename__ = "commands"
    __table_args__ = (CheckConstraint(_in("status", COMMAND_STATUSES), name="ck_commands_status"),
                      CheckConstraint(_in("safety_class", SAFETY_CLASSES), name="ck_commands_class"))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, CMD_SEQ, server_default=CMD_SEQ.next_value(), unique=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id", ondelete="RESTRICT"), index=True)
    mission_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("missions.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(40))
    safety_class: Mapped[str] = mapped_column(String(20))
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    authorized_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    transmitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    vehicle_response: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommandEvent(Base):
    __tablename__ = "command_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    command_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("commands.id", ondelete="RESTRICT"), index=True)
    action: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id", ondelete="SET NULL"))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Sample(Base):
    __tablename__ = "samples"
    __table_args__ = (CheckConstraint(_in("kind", SAMPLE_KINDS), name="ck_samples_kind"),
                      CheckConstraint(_in("position_source", POSITION_SOURCES), name="ck_samples_position"))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, SAMPLE_SEQ, server_default=SAMPLE_SEQ.next_value(), unique=True)
    label: Mapped[str] = mapped_column(String(120), unique=True)  # étiquette physique du tube ou du flacon
    kind: Mapped[str] = mapped_column(String(20))
    mission_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("missions.id", ondelete="SET NULL"), index=True)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id", ondelete="SET NULL"))
    observation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("observations.id", ondelete="SET NULL"))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    geom = mapped_column(Geometry("POINT", srid=4326), nullable=True)
    position_source: Mapped[str] = mapped_column(String(20))
    depth_m: Mapped[float | None] = mapped_column(Float)
    collector: Mapped[str] = mapped_column(String(200))  # personne ou véhicule
    preservation: Mapped[str | None] = mapped_column(String(200))  # éthanol 96 %, congélation −80 °C…
    volume_ml: Mapped[float | None] = mapped_column(Float)
    permit_reference: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SampleEvent(Base):
    """Chaîne de conservation : chaque passage de main ou opération, jamais modifié ni effacé."""

    __tablename__ = "sample_events"
    __table_args__ = (CheckConstraint(_in("action", CUSTODY_ACTIONS), name="ck_sample_events_action"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("samples.id", ondelete="RESTRICT"), index=True)
    action: Mapped[str] = mapped_column(String(30))
    holder: Mapped[str] = mapped_column(String(200))  # qui détient l'échantillon après l'opération
    location: Mapped[str | None] = mapped_column(String(300))
    note: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VehicleMedia(Base):
    """Image ou vidéo transmise par un véhicule, conservée comme fichier original avec son contexte."""

    __tablename__ = "vehicle_media"
    __table_args__ = (CheckConstraint(_in("position_source", POSITION_SOURCES), name="ck_vehicle_media_position"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id", ondelete="RESTRICT"), index=True)
    mission_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("missions.id", ondelete="SET NULL"), index=True)
    command_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("commands.id", ondelete="SET NULL"))
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stored_files.id", ondelete="RESTRICT"))
    camera_key: Mapped[str | None] = mapped_column(String(40))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    depth_m: Mapped[float | None] = mapped_column(Float)
    geom = mapped_column(Geometry("POINT", srid=4326), nullable=True)
    position_source: Mapped[str] = mapped_column(String(20), default="aucune")
    position_uncertainty_m: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)


HEALTH_SUBSYSTEMS = ("energie", "propulsion", "etancheite", "navigation", "communications", "securite", "capteurs",
                     "prelevement", "calculateur", "autre")
HEALTH_LEVELS = ("ok", "attention", "alarme", "defaut")  # du moins au plus grave


class HealthReport(Base):
    """Rapport de santé transmis par le véhicule, conservé tel quel."""

    __tablename__ = "health_reports"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id", ondelete="RESTRICT"), index=True)
    mission_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("missions.id", ondelete="SET NULL"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    measurements: Mapped[list] = mapped_column(JSONB)  # [{subsystem, name, value, unit, status, text}]


class HealthLimit(Base):
    """Seuils d'une mesure, fixés par l'équipe du véhicule avec leur justification (fiche technique, essai)."""

    __tablename__ = "health_limits"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id", ondelete="CASCADE"), index=True)
    subsystem: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(80))
    unit: Mapped[str | None] = mapped_column(String(20))
    warn_low: Mapped[float | None] = mapped_column(Float)
    warn_high: Mapped[float | None] = mapped_column(Float)
    alarm_low: Mapped[float | None] = mapped_column(Float)
    alarm_high: Mapped[float | None] = mapped_column(Float)
    justification: Mapped[str] = mapped_column(Text)
    set_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HealthAlert(Base):
    """Changement d'état d'une mesure vers attention, alarme ou défaut (ou retour à la normale)."""

    __tablename__ = "health_alerts"
    __table_args__ = (CheckConstraint(_in("level", HEALTH_LEVELS), name="ck_health_alerts_level"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id", ondelete="RESTRICT"), index=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("health_reports.id", ondelete="RESTRICT"))
    subsystem: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(80))
    level: Mapped[str] = mapped_column(String(20))
    previous_level: Mapped[str | None] = mapped_column(String(20))
    value: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HealthAck(Base):
    """Prise en compte d'une alerte par une personne, avec ce qui a été fait."""

    __tablename__ = "health_acks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    alert_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("health_alerts.id", ondelete="RESTRICT"), unique=True)
    note: Mapped[str] = mapped_column(Text)
    by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
