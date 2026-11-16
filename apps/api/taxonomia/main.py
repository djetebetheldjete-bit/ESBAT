"""Point d'entrée de l'API TAXONOMIA AI.

L'API est servie sous le préfixe /api (par le proxy du frontend ou par Nginx) :
lancer uvicorn avec `--root-path /api` en production derrière un proxy.
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from taxonomia import __version__
from taxonomia.core.config import get_settings
from taxonomia.core.db import SessionLocal
from taxonomia.modules.accounts.router import router as accounts_router
from taxonomia.modules.admin.router import router as admin_router
from taxonomia.modules.dashboard.router import router as dashboard_router
from taxonomia.modules.deep.console import router as console_router
from taxonomia.modules.deep.health import router as health_router
from taxonomia.modules.deep.router import router as deep_router
from taxonomia.modules.difference.router import router as difference_router
from taxonomia.modules.evolution.router import router as evolution_router
from taxonomia.modules.files.router import router as files_router
from taxonomia.modules.genetics.router import router as genetics_router
from taxonomia.modules.missions.router import router as missions_router
from taxonomia.modules.observations.router import router as observations_router
from taxonomia.modules.platform.router import router as platform_router
from taxonomia.modules.prototype.router import router as prototype_router
from taxonomia.modules.runs.router import router as runs_router
from taxonomia.modules.runs.service import code_version
from taxonomia.modules.sources.router import router as sources_router
from taxonomia.modules.taxonomy.router import router as taxonomy_router
from taxonomia.modules.vault.router import router as vault_router

settings = get_settings()

app = FastAPI(
    title="TAXONOMIA AI — API",
    version=__version__,
    description="Laboratoire numérique de recherche sur la biodiversité marine. "
    "Chaque donnée renvoyée est accompagnée de sa provenance.",
    docs_url="/docs",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.path.startswith(("/auth", "/admin", "/runs", "/files", "/worms", "/observations", "/radar",
                                     "/evolution", "/vault", "/missions", "/deep", "/prototype",
                                     "/difference")):
        response.headers["Cache-Control"] = "no-store"
    if settings.is_production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
        )
    return response


@app.get("/health", tags=["système"])
def health() -> dict:
    """État de l'API et de la base (utilisé par Docker et la supervision)."""
    db_ok, postgis = False, None
    try:
        with SessionLocal() as db:
            postgis = db.execute(text("SELECT postgis_lib_version()")).scalar()
            db_ok = True
    except Exception:
        pass
    return {
        "status": "ok" if db_ok else "degraded",
        "version": __version__,
        "code_version": code_version(),
        "database": "ok" if db_ok else "indisponible",
        "postgis": postgis,
    }


for r in (accounts_router, admin_router, dashboard_router, files_router, platform_router, runs_router,
          sources_router, taxonomy_router, genetics_router, observations_router, difference_router,
          evolution_router, vault_router, missions_router, deep_router,
          console_router, health_router, prototype_router):
    app.include_router(r)
