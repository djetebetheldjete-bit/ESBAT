"""Ocean Mission Planner : missions d'exploration, contrôles avant plongée, journal.

Une mission décrit une zone, une plage de profondeurs, des cibles (taxons, observations) et des points de
passage. Elle suit un circuit : brouillon → soumise → approuvée (par une autre personne) → prête (tous les
contrôles signés et un véhicule réel affecté) → en cours → terminée, ou annulée à tout moment avant la fin.
"""

import uuid
from datetime import date, datetime

from geoalchemy2 import Geometry
from sqlalchemy import CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, Sequence, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from taxonomia.core.db import Base

MISSION_SEQ = Sequence("mission_number_seq")
MISSION_STATUSES = ("brouillon", "soumise", "approuvee", "prete", "en_cours", "terminee", "annulee")
WAYPOINT_ACTIONS = ("transit", "observation", "prelevement")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class Mission(Base):
    __tablename__ = "missions"
    __table_args__ = (CheckConstraint(_in("status", MISSION_STATUSES), name="ck_missions_status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, MISSION_SEQ, server_default=MISSION_SEQ.next_value(), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    objective: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="brouillon")
    area = mapped_column(Geometry("POLYGON", srid=4326), nullable=False)
    min_depth_m: Mapped[float] = mapped_column(Float)
    max_depth_m: Mapped[float] = mapped_column(Float)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id", ondelete="SET NULL"))
    target_taxon_ids: Mapped[list] = mapped_column(JSONB, default=list)
    target_observation_ids: Mapped[list] = mapped_column(JSONB, default=list)
    waypoints: Mapped[list] = mapped_column(JSONB, default=list)  # [{lat, lon, depth_m, action, note}]
    plan_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    report: Mapped[str | None] = mapped_column(Text)  # compte rendu à la fin
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class MissionEvent(Base):
    __tablename__ = "mission_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("missions.id", ondelete="RESTRICT"), index=True)
    action: Mapped[str] = mapped_column(String(60))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MissionCheck(Base):
    """Signature d'un contrôle avant plongée. Une signature ne se modifie pas : on en ajoute une autre."""

    __tablename__ = "mission_checks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("missions.id", ondelete="RESTRICT"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(String(500))  # numéro d'autorisation, source, document
    signed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
