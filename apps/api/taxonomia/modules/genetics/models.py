"""Séquences de référence publiées (GenBank, BOLD), rattachées aux taxons du catalogue.

Chaque séquence garde son identifiant chez le fournisseur (numéro d'accession GenBank ou processid
BOLD), le nom sous lequel elle a été déposée et l'exécution qui l'a importée. TAXONOMIA ne produit
aucune séquence : il ne fait que comparer.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from taxonomia.core.db import Base


class ReferenceSequence(Base):
    __tablename__ = "reference_sequences"
    __table_args__ = (UniqueConstraint("source_key", "accession", name="uq_refseq_source_accession"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_key: Mapped[str] = mapped_column(String(20))  # ncbi | bold
    accession: Mapped[str] = mapped_column(String(80))  # numéro GenBank ou processid BOLD
    taxon_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("taxa.id", ondelete="SET NULL"), index=True)
    scientific_name: Mapped[str] = mapped_column(String(300), index=True)  # tel que déposé
    marker: Mapped[str | None] = mapped_column(String(40))
    title: Mapped[str | None] = mapped_column(Text)  # en-tête FASTA GenBank
    sequence: Mapped[str] = mapped_column(Text)
    length: Mapped[int] = mapped_column(Integer)
    bin_uri: Mapped[str | None] = mapped_column(String(40))
    country: Mapped[str | None] = mapped_column(String(120))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    genbank_accession: Mapped[str | None] = mapped_column(String(80))  # pour un enregistrement BOLD
    url: Mapped[str | None] = mapped_column(String(300))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
