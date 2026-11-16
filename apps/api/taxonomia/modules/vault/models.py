"""Discovery Evidence Vault : dossiers scientifiques permanents et hypothèses.

Un dossier rassemble, sans les recopier, les preuves déjà enregistrées ailleurs (observations, fichiers
originaux, séquences, analyses) et y ajoute ce qui lui est propre : hypothèses, résultats, références
bibliographiques. Les historiques (événements, résultats d'hypothèses) sont protégés en base contre toute
modification ou suppression (déclencheurs PostgreSQL).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Sequence, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from taxonomia.core.db import Base

DOSSIER_SEQ = Sequence("dossier_number_seq")
DOSSIER_STATUSES = ("ouvert", "clos")
HYPOTHESIS_STATUSES = ("ouverte", "soutenue", "refutee", "non_concluante")
RESULT_OUTCOMES = ("soutient", "contredit", "neutre")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class Dossier(Base):
    __tablename__ = "dossiers"
    __table_args__ = (CheckConstraint(_in("status", DOSSIER_STATUSES), name="ck_dossiers_status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, DOSSIER_SEQ, server_default=DOSSIER_SEQ.next_value(), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ouvert")
    observation_ids: Mapped[list] = mapped_column(JSONB, default=list)
    run_ids: Mapped[list] = mapped_column(JSONB, default=list)  # analyses rattachées
    taxon_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("taxa.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    report_reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    report_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    report_reviewed_hash: Mapped[str | None] = mapped_column(String(64))  # empreinte du contenu relu
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class DossierEvent(Base):
    __tablename__ = "dossier_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dossier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dossiers.id", ondelete="RESTRICT"), index=True)
    action: Mapped[str] = mapped_column(String(60))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BibReference(Base):
    __tablename__ = "dossier_references"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dossier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dossiers.id", ondelete="CASCADE"), index=True)
    citation: Mapped[str] = mapped_column(Text)
    doi: Mapped[str | None] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(String(500))
    added_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Hypothesis(Base):
    __tablename__ = "hypotheses"
    __table_args__ = (CheckConstraint(_in("status", HYPOTHESIS_STATUSES), name="ck_hypotheses_status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dossier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dossiers.id", ondelete="CASCADE"), index=True)
    rank: Mapped[int] = mapped_column(Integer)  # H1, H2… dans le dossier
    kind: Mapped[str] = mapped_column(String(40))
    statement: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ouverte")
    evidence_for: Mapped[list] = mapped_column(JSONB, default=list)
    evidence_against: Mapped[list] = mapped_column(JSONB, default=list)
    missing: Mapped[list] = mapped_column(JSONB, default=list)
    analyses: Mapped[list] = mapped_column(JSONB, default=list)
    protocol: Mapped[list] = mapped_column(JSONB, default=list)
    generated_from: Mapped[dict] = mapped_column(JSONB, default=dict)  # exécution et règles d'origine
    status_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HypothesisResult(Base):
    __tablename__ = "hypothesis_results"
    __table_args__ = (CheckConstraint(_in("outcome", RESULT_OUTCOMES), name="ck_hyp_results_outcome"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hypothesis_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hypotheses.id", ondelete="RESTRICT"), index=True)
    outcome: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stored_files.id", ondelete="SET NULL"))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
