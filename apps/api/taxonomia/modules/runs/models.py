"""Registre des exécutions : chaque traitement ou analyse est enregistré pour être reproductible."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from taxonomia.core.db import Base
from taxonomia.core.provenance import check_in


class RunStatus(str, enum.Enum):
    EN_ATTENTE = "en_attente"  # dans la file, en attente du worker
    EN_COURS = "en_cours"
    REUSSIE = "reussie"
    ECHOUEE = "echouee"


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(check_in("status", RunStatus), name="ck_runs_status"),
        Index("ix_runs_started_at", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(80), index=True)  # ex. "regions.import"
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default=RunStatus.EN_COURS.value)
    started_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )  # NULL = lancée par le système ou en ligne de commande
    trigger: Mapped[str] = mapped_column(String(30))  # api | cli | planificateur
    # Reproductibilité
    code_version: Mapped[str] = mapped_column(String(80))  # commit Git ou « inconnu »
    app_version: Mapped[str] = mapped_column(String(30))
    environment: Mapped[dict] = mapped_column(JSONB)  # versions Python et bibliothèques clés
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    inputs: Mapped[list] = mapped_column(JSONB, default=list)  # [{ref, sha256, size, nature}]
    outputs: Mapped[dict] = mapped_column(JSONB, default=dict)
    log: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text)
    replay_of: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
