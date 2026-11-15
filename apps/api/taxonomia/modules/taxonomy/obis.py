"""Client OBIS (Ocean Biodiversity Information System), API v3, sans clé.

Documentation : https://api.obis.org — l'API sert de petits sous-ensembles ; pour de gros volumes,
OBIS recommande ses exports GeoParquet. TAXONOMIA importe donc au plus `obis_max_records`
occurrences par demande, page par page (paramètre `after`), et n'en fait jamais une copie complète.

Limites rappelées à l'affichage : une occurrence atteste une présence observée et publiée, pas une
abondance ; l'absence d'occurrence n'est pas une preuve d'absence.
"""

from datetime import UTC, datetime

from geoalchemy2.shape import from_shape
from shapely.geometry import Point
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.core.config import get_settings
from taxonomia.modules.runs.service import RunRecorder
from taxonomia.modules.sources.http import SourceError, get_json
from taxonomia.modules.taxonomy.models import Occurrence, Taxon

PAGE_SIZE = 1000
MAX_DATASET_LOOKUPS = 50
KEPT_FIELDS = ("id", "scientificName", "aphiaID", "decimalLongitude", "decimalLatitude", "eventDate", "date_year",
               "minimumDepthInMeters", "maximumDepthInMeters", "depth", "basisOfRecord", "occurrenceStatus",
               "dataset_id", "institutionCode", "collectionCode", "catalogNumber", "recordedBy", "identifiedBy",
               "coordinateUncertaintyInMeters", "country", "locality")


def _api() -> str:
    return get_settings().obis_api.rstrip("/")


def _float(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None  # NaN exclu


def import_occurrences(db: Session, rec: RunRecorder, taxon: Taxon, max_records: int) -> dict:
    s = get_settings()
    max_records = max(1, min(max_records, s.obis_max_records))
    after: str | None = None
    received = created = updated = skipped = 0
    total: int | None = None
    datasets: set[str] = set()
    now = datetime.now(UTC)

    while received < max_records:
        size = min(PAGE_SIZE, max_records - received)
        body, meta = get_json(db, "obis", f"{_api()}/occurrence",
                              {"taxonid": taxon.aphia_id, "size": size, "after": after}, use_cache=False)
        rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra=meta.as_input())
        if not isinstance(body, dict) or not isinstance(body.get("results"), list):
            raise SourceError("Réponse OBIS inattendue : liste « results » absente.")
        if total is None and isinstance(body.get("total"), int):
            total = body["total"]
        rows = body["results"]
        if not rows:
            break
        for r in rows:
            received += 1
            lon, lat = _float(r.get("decimalLongitude")), _float(r.get("decimalLatitude"))
            rid = r.get("id")
            if (not rid or lon is None or lat is None or not -180 <= lon <= 180 or not -90 <= lat <= 90
                    or str(r.get("occurrenceStatus", "")).lower() == "absent"):
                skipped += 1
                continue
            occ = db.scalar(select(Occurrence).where(Occurrence.source_record_id == str(rid)))
            if occ is None:
                occ = Occurrence(source_record_id=str(rid), source_key="obis")
                db.add(occ)
                created += 1
            else:
                updated += 1
            occ.taxon_id = taxon.id
            occ.aphia_id = r.get("aphiaID")
            occ.scientific_name = r.get("scientificName")
            occ.geom = from_shape(Point(lon, lat), srid=4326)
            occ.event_date = (str(r["eventDate"])[:80] if r.get("eventDate") else None)
            occ.year = r.get("date_year") if isinstance(r.get("date_year"), int) else None
            occ.min_depth_m = _float(r.get("minimumDepthInMeters"))
            occ.max_depth_m = _float(r.get("maximumDepthInMeters"))
            if occ.min_depth_m is None and occ.max_depth_m is None and _float(r.get("depth")) is not None:
                occ.min_depth_m = occ.max_depth_m = _float(r.get("depth"))
            occ.basis_of_record = r.get("basisOfRecord")
            occ.dataset_id = r.get("dataset_id")
            occ.institution_code = (str(r["institutionCode"])[:200] if r.get("institutionCode") else None)
            occ.record = {k: r[k] for k in KEPT_FIELDS if k in r}
            occ.run_id = rec.run.id
            occ.fetched_at = now
            if occ.dataset_id:
                datasets.add(occ.dataset_id)
        db.flush()
        after = rows[-1].get("id")
        if len(rows) < size or not after:
            break

    names = _dataset_titles(db, rec, sorted(datasets))
    for ds_id, title in names.items():
        db.query(Occurrence).filter(Occurrence.dataset_id == ds_id, Occurrence.dataset_name.is_(None)).update(
            {"dataset_name": title[:400]}, synchronize_session=False)
    taxon.obis_total_records = total
    stored = db.scalar(select(func.count(Occurrence.id)).where(Occurrence.taxon_id == taxon.id))
    rec.log(f"OBIS annonce {total if total is not None else 'un nombre inconnu de'} occurrence(s) ; "
            f"{received} reçue(s), {created} créée(s), {updated} mise(s) à jour, {skipped} ignorée(s) "
            "(sans coordonnées valides ou absences).")
    return {"total_at_source": total, "received": received, "created": created, "updated": updated,
            "skipped": skipped, "stored_for_taxon": stored, "datasets": len(datasets),
            "truncated": total is not None and received < total}


def _dataset_titles(db: Session, rec: RunRecorder, ids: list[str]) -> dict[str, str]:
    """Titres des jeux de données OBIS (pour la citation). Les échecs n'interrompent pas l'import."""
    out: dict[str, str] = {}
    for ds_id in ids[:MAX_DATASET_LOOKUPS]:
        try:
            body, meta = get_json(db, "obis", f"{_api()}/dataset/{ds_id}", missing_codes={404})
        except SourceError as exc:
            rec.log(f"Titre du jeu de données {ds_id} non obtenu : {exc}")
            continue
        rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra=meta.as_input())
        results = body.get("results") if isinstance(body, dict) else None
        if isinstance(results, list) and results and isinstance(results[0], dict) and results[0].get("title"):
            out[ds_id] = str(results[0]["title"])
    if len(ids) > MAX_DATASET_LOOKUPS:
        rec.log(f"{len(ids) - MAX_DATASET_LOOKUPS} jeu(x) de données sans titre récupéré (limite de requêtes).")
    return out


def run_import(db: Session, rec: RunRecorder) -> dict:
    """Point d'entrée des exécutions « obis.occurrences » (worker)."""
    taxon = db.get(Taxon, rec.run.params["taxon_id"])
    if taxon is None:
        raise SourceError("Taxon introuvable dans le catalogue.")
    res = import_occurrences(db, rec, taxon, int(rec.run.params.get("max_records") or get_settings().obis_max_records))
    rec.set_outputs(taxon_id=str(taxon.id), scientific_name=taxon.scientific_name, **res)
    return res
