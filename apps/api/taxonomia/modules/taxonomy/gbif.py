"""Client GBIF (Global Biodiversity Information Facility), API v1, sans compte pour la recherche.

Documentation : https://techdocs.gbif.org/en/openapi/
- species/match : rapprochement du nom WoRMS avec le référentiel GBIF (vérification croisée) ;
- occurrence/search : occurrences avec coordonnées, par pages de 300 au plus ; au-delà de quelques
  milliers, GBIF recommande l'API de téléchargement (compte GBIF), non utilisée ici.
Les occurrences GBIF et OBIS se recoupent souvent (OBIS publie aussi via GBIF) : les doublons
possibles sont signalés, pas supprimés automatiquement.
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

PAGE = 300
KEPT = ("key", "scientificName", "decimalLatitude", "decimalLongitude", "eventDate", "year", "depth",
        "basisOfRecord", "datasetKey", "datasetName", "license", "institutionCode", "occurrenceStatus", "country")


def match(db: Session, taxon: Taxon) -> dict:
    s = get_settings()
    body, meta = get_json(db, "gbif", f"{s.gbif_api}/species/match", {"name": taxon.scientific_name, "strict": "true"})
    if not isinstance(body, dict):
        raise SourceError("Réponse GBIF inattendue.")
    return {"match_type": body.get("matchType"), "confidence": body.get("confidence"),
            "usage_key": body.get("usageKey"), "scientific_name": body.get("scientificName"),
            "status": body.get("status"), "rank": body.get("rank"), "family": body.get("family"),
            "url": f"https://www.gbif.org/species/{body['usageKey']}" if body.get("usageKey") else None,
            "fetched_at": meta.fetched_at, "sha256": meta.sha256}


def _float(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def import_occurrences(db: Session, rec: RunRecorder, taxon: Taxon, max_records: int) -> dict:
    s = get_settings()
    m = match(db, taxon)
    if not m["usage_key"] or m["match_type"] in (None, "NONE"):
        raise SourceError(f"GBIF ne reconnaît pas le nom « {taxon.scientific_name} ».")
    received = created = skipped = 0
    total = None
    offset = 0
    now = datetime.now(UTC)
    while received < max_records:
        limit = min(PAGE, max_records - received)
        body, meta = get_json(db, "gbif", f"{s.gbif_api}/occurrence/search", {
            "taxonKey": m["usage_key"], "hasCoordinate": "true", "hasGeospatialIssue": "false",
            "occurrenceStatus": "PRESENT", "limit": limit, "offset": offset}, use_cache=False)
        rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra=meta.as_input())
        if not isinstance(body, dict) or not isinstance(body.get("results"), list):
            raise SourceError("Réponse GBIF inattendue : liste « results » absente.")
        total = body.get("count", total)
        rows = body["results"]
        for r in rows:
            received += 1
            lon, lat = _float(r.get("decimalLongitude")), _float(r.get("decimalLatitude"))
            if r.get("key") is None or lon is None or lat is None or not -180 <= lon <= 180 or not -90 <= lat <= 90:
                skipped += 1
                continue
            rid = f"gbif:{r['key']}"
            occ = db.scalar(select(Occurrence).where(Occurrence.source_record_id == rid))
            if occ is None:
                occ = Occurrence(source_record_id=rid, source_key="gbif")
                db.add(occ)
                created += 1
            occ.taxon_id = taxon.id
            occ.scientific_name = r.get("scientificName")
            occ.geom = from_shape(Point(lon, lat), srid=4326)
            occ.event_date = str(r["eventDate"])[:80] if r.get("eventDate") else None
            occ.year = r.get("year") if isinstance(r.get("year"), int) else None
            occ.min_depth_m = occ.max_depth_m = _float(r.get("depth"))
            occ.basis_of_record = r.get("basisOfRecord")
            occ.dataset_id = r.get("datasetKey")
            occ.dataset_name = (str(r["datasetName"])[:400] if r.get("datasetName") else None)
            occ.institution_code = (str(r["institutionCode"])[:200] if r.get("institutionCode") else None)
            occ.record = {k: r[k] for k in KEPT if k in r}
            occ.run_id = rec.run.id
            occ.fetched_at = now
        db.flush()
        offset += len(rows)
        if body.get("endOfRecords") or len(rows) < limit:
            break
    stored = db.scalar(select(func.count(Occurrence.id)).where(Occurrence.taxon_id == taxon.id,
                                                               Occurrence.source_key == "gbif"))
    rec.log(f"GBIF annonce {total} occurrence(s) ; {received} reçue(s), {created} créée(s), {skipped} ignorée(s).")
    return {"gbif_match": {k: m[k] for k in ("match_type", "confidence", "usage_key", "scientific_name")},
            "total_at_source": total, "received": received, "created": created, "skipped": skipped,
            "stored_from_gbif": stored, "truncated": total is not None and received < total,
            "note": "OBIS publie aussi ses données via GBIF : des doublons entre les deux sources sont possibles."}


def run_import(db: Session, rec: RunRecorder) -> dict:
    taxon = db.get(Taxon, rec.run.params["taxon_id"])
    if taxon is None:
        raise SourceError("Taxon introuvable dans le catalogue.")
    res = import_occurrences(db, rec, taxon, int(rec.run.params.get("max_records") or 1000))
    rec.set_outputs(taxon_id=str(taxon.id), scientific_name=taxon.scientific_name, **res)
    return res
