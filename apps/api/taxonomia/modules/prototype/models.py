"""Phase 5, laboratoire du prototype TAXONOMIA DEEP : exigences, nomenclature, essais, maintenance.

Tout y est saisi par l'équipe : la plateforme ne fournit aucune valeur de coût, de profondeur ou de
résultat d'essai. Elle relie les exigences aux essais qui les vérifient, exige une relecture par une autre
personne, et n'accepte une profondeur certifiée que si un essai en caisson pressurisé relu l'atteste.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, Sequence, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from taxonomia.core.db import Base

REQ_SEQ = Sequence("requirement_number_seq")
TEST_SEQ = Sequence("test_number_seq")
REQ_CATEGORIES = ("securite", "structure", "profondeur", "navigation", "communications", "energie", "propulsion",
                  "imagerie", "prelevement", "logiciel", "reglementation")
VERIFICATION = ("analyse", "essai", "inspection", "demonstration")
REQ_STATUSES = ("proposee", "validee", "verifiee", "non_conforme", "abandonnee")
COMPONENT_STATUSES = ("a_choisir", "devis", "commande", "recu", "installe", "rejete")
TEST_KINDS = ("banc", "etancheite", "pression", "bassin", "mer")
TEST_STATUSES = ("planifie", "realise", "relu")
MAINTENANCE_KINDS = ("inspection", "reparation", "remplacement", "etalonnage", "incident")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class Requirement(Base):
    __tablename__ = "requirements"
    __table_args__ = (CheckConstraint(_in("status", REQ_STATUSES), name="ck_requirements_status"),
                      CheckConstraint(_in("category", REQ_CATEGORIES), name="ck_requirements_category"),
                      CheckConstraint(_in("verification", VERIFICATION), name="ck_requirements_verification"))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, REQ_SEQ, server_default=REQ_SEQ.next_value(), unique=True)
    category: Mapped[str] = mapped_column(String(20))
    statement: Mapped[str] = mapped_column(Text)  # « Le véhicule doit… », mesurable
    rationale: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(300))  # cahier des charges, norme, retour d'essai…
    verification: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="proposee")
    status_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    validated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class Component(Base):
    __tablename__ = "components"
    __table_args__ = (CheckConstraint(_in("status", COMPONENT_STATUSES), name="ck_components_status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subsystem: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    reference: Mapped[str | None] = mapped_column(String(200))  # référence fabricant
    supplier: Mapped[str | None] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_cost: Mapped[float | None] = mapped_column(Float)  # tel que devisé ou facturé
    currency: Mapped[str | None] = mapped_column(String(3))  # code ISO 4217 : XOF, EUR, USD…
    cost_source: Mapped[str | None] = mapped_column(String(300))  # devis n°, facture n°
    status: Mapped[str] = mapped_column(String(20), default="a_choisir")
    datasheet_url: Mapped[str | None] = mapped_column(String(500))
    requirement_ids: Mapped[list] = mapped_column(JSONB, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class TestCampaign(Base):
    __tablename__ = "test_campaigns"
    __table_args__ = (CheckConstraint(_in("kind", TEST_KINDS), name="ck_tests_kind"),
                      CheckConstraint(_in("status", TEST_STATUSES), name="ck_tests_status"))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, TEST_SEQ, server_default=TEST_SEQ.next_value(), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id", ondelete="SET NULL"))
    planned_date: Mapped[date | None] = mapped_column(Date)
    location: Mapped[str | None] = mapped_column(String(300))
    procedure: Mapped[str] = mapped_column(Text)
    requirement_ids: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="planifie")
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    conducted_by: Mapped[str | None] = mapped_column(String(300))
    results: Mapped[list] = mapped_column(JSONB, default=list)  # [{requirement_id, outcome, measured, note}]
    conclusion: Mapped[str | None] = mapped_column(Text)
    max_depth_tested_m: Mapped[float | None] = mapped_column(Float)  # essai en caisson : pression équivalente
    file_ids: Mapped[list] = mapped_column(JSONB, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MaintenanceEntry(Base):
    """Journal de maintenance du véhicule : chaque entrée est définitive."""

    __tablename__ = "maintenance_entries"
    __table_args__ = (CheckConstraint(_in("kind", MAINTENANCE_KINDS), name="ck_maintenance_kind"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id", ondelete="RESTRICT"), index=True)
    component_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("components.id", ondelete="SET NULL"))
    subsystem: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)
    performed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    performed_by: Mapped[str] = mapped_column(String(300))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
