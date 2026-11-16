"""Configuration de l'API, lue depuis les variables d'environnement (fichier .env)."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "change-me-in-production-please-32+chars"
_REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "TAXONOMIA AI"
    environment: str = Field(default="development", description="development | production")

    database_url: str = "postgresql+psycopg://taxonomia:taxonomia@localhost:5432/taxonomia"
    redis_url: str | None = None

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        """Les hébergeurs fournissent souvent « postgres:// » : le pilote psycopg 3 est imposé."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    # Sécurité
    jwt_secret: str = Field(default=_DEV_SECRET, min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    cookie_secure: bool = False  # True obligatoire en production (HTTPS)
    cors_origins: list[str] = ["http://localhost:3000"]
    login_max_attempts: int = 5
    login_window_seconds: int = 300

    # Fichiers scientifiques originaux (photos, vidéos, sons, séquences). Stockage local en phase 1,
    # stockage d'objets compatible S3 prévu ensuite : l'interface de stockage est la même.
    storage_dir: str = str(_REPO_ROOT / "data" / "files")
    max_upload_mb: int = 200
    # False sur un hébergement sans stockage permanent (version de démonstration) : on refuse les dépôts plutôt
    # que de perdre des fichiers originaux au premier redémarrage.
    uploads_enabled: bool = True

    # Sources scientifiques. Aucune clé n'est nécessaire pour WoRMS et OBIS.
    worms_api: str = "https://www.marinespecies.org/rest"
    obis_api: str = "https://api.obis.org/v3"
    # Adresse de contact transmise aux fournisseurs dans l'en-tête User-Agent (bonne pratique d'usage).
    contact_email: str | None = None
    source_cache_hours: int = 24 * 7  # durée de validité d'une réponse mise en cache
    obis_max_records: int = 5000  # plafond d'occurrences importées par demande (pas de copie de base)
    gbif_api: str = "https://api.gbif.org/v1"
    ncbi_eutils: str = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    ncbi_blast: str = "https://blast.ncbi.nlm.nih.gov/Blast.cgi"
    bold_api: str = "https://portal.boldsystems.org/api"
    fathomnet_api: str = "https://database.fathomnet.org/api"
    max_reference_sequences: int = 200  # séquences de référence gardées par source et par taxon
    # Identifiants : jamais renvoyés par l'API, seule leur présence est signalée aux admins.
    ncbi_api_key: str | None = None
    gbif_username: str | None = None
    gbif_password: str | None = None

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @model_validator(mode="after")
    def _production_safety(self) -> "Settings":
        if self.is_production:
            if self.jwt_secret == _DEV_SECRET:
                raise ValueError("JWT_SECRET doit être défini en production (secret de développement détecté)")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE=true est obligatoire en production (HTTPS)")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
