"""Point d'import unique de tous les modèles (utilisé par Alembic et les tests)."""

from taxonomia.modules.accounts.models import AuditLog, RefreshToken, Role, User  # noqa: F401
from taxonomia.modules.deep.models import (  # noqa: F401
    Command,
    CommandEvent,
    HealthAck,
    HealthAlert,
    HealthLimit,
    HealthReport,
    Sample,
    SampleEvent,
    Telemetry,
    Vehicle,
    VehicleMedia,
)
from taxonomia.modules.files.models import StoredFile  # noqa: F401
from taxonomia.modules.genetics.models import ReferenceSequence  # noqa: F401
from taxonomia.modules.missions.models import Mission, MissionCheck, MissionEvent  # noqa: F401
from taxonomia.modules.observations.models import Observation, ObservationEvent, RadarCandidate  # noqa: F401
from taxonomia.modules.prototype.models import Component, MaintenanceEntry, Requirement, TestCampaign  # noqa: F401
from taxonomia.modules.runs.models import Run, RunStatus  # noqa: F401
from taxonomia.modules.sources.models import SourceCache, SourceCall  # noqa: F401
from taxonomia.modules.taxonomy.models import Occurrence, Taxon  # noqa: F401
from taxonomia.modules.vault.models import (  # noqa: F401,E501
    BibReference,
    Dossier,
    DossierEvent,
    Hypothesis,
    HypothesisResult,
)
