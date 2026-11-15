"""Observations soumises à Multi-Sense, et dossiers de l'Unknown Life Radar.

Une observation réunit ce qu'un chercheur a réellement relevé : médias originaux, position, profondeur,
température, salinité, habitat, mesures morphologiques, séquence d'ADN, et éventuellement le nom qu'il
propose. Rien n'y est complété automatiquement. Chaque modification est inscrite dans un historique
non modifiable (observation_events).
"""

import enum
import uuid
from datetime import date, datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from taxonomia.core.db import Base
from taxonomia.core.provenance import check_in


class ObservationStatus(str, enum.Enum):
    SOUMISE = "soumise"  # pas encore analysée
    ANALYSEE = "analysee"  # au moins une analyse Multi-Sense
    IDENTIFIEE = "identifiee"  # identification validée par un taxonomiste
    A_VERIFIER = "a_verifier"  # signalée par l'Unknown Life Radar


OBS_SEQ = Sequence("observation_number_seq")
RADAR_SEQ = Sequence("radar_number_seq")


class Observation(Base):
    __tablename__ = "observations"
    __table_args__ = (CheckConstraint(check_in("status", ObservationStatus), name="ck_observations_status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, OBS_SEQ, server_default=OBS_SEQ.next_value(), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    observed_on: Mapped[date | None] = mapped_column(Date)
    geom = mapped_column(Geometry("POINT", srid=4326), nullable=True)
    depth_m: Mapped[float | None] = mapped_column(Float)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    salinity_psu: Mapped[float | None] = mapped_column(Float)
    habitat: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    morphology: Mapped[list] = mapped_column(JSONB, default=list)  # [{trait, value, unit}]
    sequence: Mapped[str | None] = mapped_column(Text)
    sequence_marker: Mapped[str | None] = mapped_column(String(40))
    file_ids: Mapped[list] = mapped_column(JSONB, default=list)  # identifiants de stored_files
    proposed_taxon_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("taxa.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default=ObservationStatus.SOUMISE.value)
    identified_taxon_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("taxa.id", ondelete="SET NULL"))
    identified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    identification_note: Mapped[str | None] = mapped_column(Text)
    last_analysis_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class ObservationEvent(Base):
    __tablename__ = "observation_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    observation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("observations.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(60))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RadarCandidate(Base):
    """Observation qui ne correspond pas aux références. Jamais présentée comme une nouvelle espèce."""

    __tablename__ = "radar_candidates"
    __table_args__ = (UniqueConstraint("observation_id", name="uq_radar_observation"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, RADAR_SEQ, server_default=RADAR_SEQ.next_value(), unique=True)
    observation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("observations.id", ondelete="CASCADE"))
    reasons: Mapped[list] = mapped_column(JSONB, default=list)
    checks: Mapped[list] = mapped_column(JSONB, default=list)  # [{key, label, result, detail}]
    level: Mapped[str] = mapped_column(String(4))
    level_reason: Mapped[str] = mapped_column(Text)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    review_status: Mapped[str | None] = mapped_column(String(30))  # explique | a_approfondir | confirme
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())
