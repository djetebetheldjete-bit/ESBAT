"""Catalogue scientifique : taxons (référentiel WoRMS) et occurrences (OBIS).

Un taxon n'est créé qu'à partir d'une fiche WoRMS réellement lue : TAXONOMIA n'invente aucun nom.
Une occurrence n'est créée qu'à partir d'un enregistrement OBIS : elle garde son identifiant OBIS,
son jeu de données d'origine et l'enregistrement brut reçu.
"""

import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from taxonomia.core.db import Base


class Taxon(Base):
    __tablename__ = "taxa"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    aphia_id: Mapped[int] = mapped_column(Integer, unique=True)
    scientific_name: Mapped[str] = mapped_column(String(300))
    authority: Mapped[str | None] = mapped_column(String(300))
    rank: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str | None] = mapped_column(String(60))  # accepted, unaccepted, … (tel que WoRMS)
    unaccept_reason: Mapped[str | None] = mapped_column(Text)
    valid_aphia_id: Mapped[int | None] = mapped_column(Integer)
    valid_name: Mapped[str | None] = mapped_column(String(300))
    valid_authority: Mapped[str | None] = mapped_column(String(300))
    kingdom: Mapped[str | None] = mapped_column(String(120))
    phylum: Mapped[str | None] = mapped_column(String(120))
    class_name: Mapped[str | None] = mapped_column(String(120))
    order_name: Mapped[str | None] = mapped_column(String(120))
    family: Mapped[str | None] = mapped_column(String(120))
    genus: Mapped[str | None] = mapped_column(String(120))
    classification: Mapped[list] = mapped_column(JSONB, default=list)  # [{aphia_id, rank, name}]
    synonyms: Mapped[list] = mapped_column(JSONB, default=list)  # [{aphia_id, name, authority, status}]
    vernaculars: Mapped[list] = mapped_column(JSONB, default=list)  # [{name, language}]
    is_marine: Mapped[bool | None] = mapped_column(Boolean)
    is_brackish: Mapped[bool | None] = mapped_column(Boolean)
    is_freshwater: Mapped[bool | None] = mapped_column(Boolean)
    is_terrestrial: Mapped[bool | None] = mapped_column(Boolean)
    is_extinct: Mapped[bool | None] = mapped_column(Boolean)
    worms_url: Mapped[str | None] = mapped_column(String(300))
    lsid: Mapped[str | None] = mapped_column(String(200))
    worms_citation: Mapped[str | None] = mapped_column(Text)
    worms_modified: Mapped[str | None] = mapped_column(String(40))
    # Protection des espèces sensibles : décidée par un taxonomiste ou un administrateur, avec motif
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False)
    sensitive_reason: Mapped[str | None] = mapped_column(Text)
    # Provenance de la fiche
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_sha256: Mapped[str | None] = mapped_column(String(64))
    obis_total_records: Mapped[int | None] = mapped_column(Integer)  # nombre annoncé par OBIS
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


Index("ix_taxa_name_lower", func.lower(Taxon.scientific_name))


class Occurrence(Base):
    __tablename__ = "occurrences"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_key: Mapped[str] = mapped_column(String(40), default="obis")
    source_record_id: Mapped[str] = mapped_column(String(80), unique=True)  # identifiant OBIS
    taxon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("taxa.id", ondelete="CASCADE"), index=True)
    aphia_id: Mapped[int | None] = mapped_column(Integer)
    scientific_name: Mapped[str | None] = mapped_column(String(300))  # tel que publié
    geom = mapped_column(Geometry("POINT", srid=4326))  # index spatial GiST créé par GeoAlchemy
    event_date: Mapped[str | None] = mapped_column(String(80))  # tel que publié (dates ou intervalles)
    year: Mapped[int | None] = mapped_column(Integer)
    min_depth_m: Mapped[float | None] = mapped_column(Float)
    max_depth_m: Mapped[float | None] = mapped_column(Float)
    basis_of_record: Mapped[str | None] = mapped_column(String(60))
    dataset_id: Mapped[str | None] = mapped_column(String(80), index=True)
    dataset_name: Mapped[str | None] = mapped_column(String(400))
    institution_code: Mapped[str | None] = mapped_column(String(200))
    record: Mapped[dict] = mapped_column(JSONB, default=dict)  # champs bruts retenus
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
