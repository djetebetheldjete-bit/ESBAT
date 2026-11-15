"""Client WoRMS (World Register of Marine Species), service REST officiel, sans clé.

Documentation : https://www.marinespecies.org/rest/
WoRMS répond 204 (sans contenu) quand rien ne correspond : ce n'est pas une erreur.
Les listes sont paginées par 50 (paramètre offset, à partir de 1).
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.core.config import get_settings
from taxonomia.modules.runs.service import RunRecorder
from taxonomia.modules.sources.http import SourceError, get_json
from taxonomia.modules.sources.registry import source
from taxonomia.modules.taxonomy.models import Taxon

PAGE = 50
MAX_PAGES = 10  # synonymes : 500 au plus, au-delà la liste est signalée tronquée


def _api() -> str:
    return get_settings().worms_api.rstrip("/")


def _bool(v) -> bool | None:
    return None if v is None else bool(v)


def search(db: Session, name: str, *, fuzzy: bool = True, marine_only: bool = True) -> list[dict]:
    """Recherche de noms dans WoRMS (50 premiers résultats), sans rien enregistrer au catalogue."""
    name = name.strip()
    if len(name) < 3:
        raise SourceError("Saisissez au moins 3 caractères.")
    body, _ = get_json(db, "worms", f"{_api()}/AphiaRecordsByName/{name}",
                       {"like": str(fuzzy).lower(), "marine_only": str(marine_only).lower(), "offset": 1})
    db.commit()
    records = body if isinstance(body, list) else []
    return [summary(r) for r in records if isinstance(r, dict) and r.get("AphiaID")]


def summary(r: dict) -> dict:
    return {"aphia_id": r.get("AphiaID"), "scientific_name": r.get("scientificname"),
            "authority": r.get("authority"), "rank": r.get("rank"), "status": r.get("status"),
            "valid_aphia_id": r.get("valid_AphiaID"), "valid_name": r.get("valid_name"),
            "family": r.get("family"), "class_name": r.get("class"), "is_marine": _bool(r.get("isMarine")),
            "is_extinct": _bool(r.get("isExtinct")), "url": r.get("url")}


def _classification(node: dict | None) -> list[dict]:
    out = []
    while isinstance(node, dict) and node.get("AphiaID"):
        out.append({"aphia_id": node["AphiaID"], "rank": node.get("rank"), "name": node.get("scientificname")})
        node = node.get("child")
    return out


def _synonyms(db: Session, rec: RunRecorder | None, aphia_id: int) -> tuple[list[dict], bool]:
    out: list[dict] = []
    for page in range(MAX_PAGES):
        body, meta = get_json(db, "worms", f"{_api()}/AphiaSynonymsByAphiaID/{aphia_id}", {"offset": 1 + page * PAGE})
        if rec:
            rec.add_input(meta.url, sha256=meta.sha256, nature="referentiel", extra=meta.as_input())
        rows = body if isinstance(body, list) else []
        out += [{"aphia_id": s.get("AphiaID"), "name": s.get("scientificname"), "authority": s.get("authority"),
                 "status": s.get("status"), "reason": s.get("unacceptreason")} for s in rows]
        if len(rows) < PAGE:
            return out, False
    return out, True


def fetch_record(db: Session, aphia_id: int) -> tuple[dict, object]:
    body, meta = get_json(db, "worms", f"{_api()}/AphiaRecordByAphiaID/{aphia_id}", missing_codes={404})
    if not isinstance(body, dict) or not body.get("AphiaID"):
        raise SourceError(f"Aucune fiche WoRMS pour l'AphiaID {aphia_id}.")
    return body, meta


def import_taxon(db: Session, rec: RunRecorder, aphia_id: int, *, follow_valid: bool = True) -> Taxon:
    """Crée ou met à jour la fiche d'un taxon à partir de WoRMS (fiche, classification, synonymes, noms)."""
    record, meta = fetch_record(db, aphia_id)
    rec.add_input(meta.url, sha256=meta.sha256, nature="referentiel", extra=meta.as_input())
    cls_body, cls_meta = get_json(db, "worms", f"{_api()}/AphiaClassificationByAphiaID/{aphia_id}")
    rec.add_input(cls_meta.url, sha256=cls_meta.sha256, nature="referentiel", extra=cls_meta.as_input())
    synonyms, truncated = _synonyms(db, rec, aphia_id)
    vern_body, vern_meta = get_json(db, "worms", f"{_api()}/AphiaVernacularsByAphiaID/{aphia_id}")
    rec.add_input(vern_meta.url, sha256=vern_meta.sha256, nature="referentiel", extra=vern_meta.as_input())

    taxon = db.scalar(select(Taxon).where(Taxon.aphia_id == aphia_id))
    created = taxon is None
    if created:
        taxon = Taxon(aphia_id=aphia_id)
        db.add(taxon)
    taxon.scientific_name = record.get("scientificname") or str(aphia_id)
    taxon.authority = record.get("authority")
    taxon.rank = record.get("rank")
    taxon.status = record.get("status")
    taxon.unaccept_reason = record.get("unacceptreason")
    taxon.valid_aphia_id = record.get("valid_AphiaID")
    taxon.valid_name = record.get("valid_name")
    taxon.valid_authority = record.get("valid_authority")
    for attr, key in (("kingdom", "kingdom"), ("phylum", "phylum"), ("class_name", "class"),
                      ("order_name", "order"), ("family", "family"), ("genus", "genus")):
        setattr(taxon, attr, record.get(key))
    taxon.classification = _classification(cls_body if isinstance(cls_body, dict) else None)
    taxon.synonyms = synonyms
    taxon.vernaculars = [{"name": v.get("vernacular"), "language": v.get("language")}
                         for v in (vern_body if isinstance(vern_body, list) else [])]
    for attr, key in (("is_marine", "isMarine"), ("is_brackish", "isBrackish"), ("is_freshwater", "isFreshwater"),
                      ("is_terrestrial", "isTerrestrial"), ("is_extinct", "isExtinct")):
        setattr(taxon, attr, _bool(record.get(key)))
    taxon.worms_url = record.get("url")
    taxon.lsid = record.get("lsid")
    now = datetime.now(UTC)
    taxon.worms_citation = record.get("citation") or source("worms").citation.format(
        year=now.year, date=now.date().isoformat())
    taxon.worms_modified = record.get("modified")
    taxon.fetched_at = meta.fetched_at
    taxon.source_sha256 = meta.sha256
    taxon.run_id = rec.run.id
    db.flush()
    rec.log(f"{'Créé' if created else 'Mis à jour'} : {taxon.scientific_name} (AphiaID {aphia_id}, "
            f"statut WoRMS « {taxon.status} »), {len(synonyms)} synonyme(s)"
            + (" — liste tronquée" if truncated else ""))
    if follow_valid and taxon.valid_aphia_id and taxon.valid_aphia_id != aphia_id:
        rec.log(f"Nom non valide : import du nom valide {taxon.valid_name} (AphiaID {taxon.valid_aphia_id}).")
        import_taxon(db, rec, taxon.valid_aphia_id, follow_valid=False)
    return taxon


def run_import(db: Session, rec: RunRecorder) -> dict:
    """Point d'entrée des exécutions « worms.import »."""
    taxon = import_taxon(db, rec, int(rec.run.params["aphia_id"]))
    rec.set_outputs(taxon_id=str(taxon.id), aphia_id=taxon.aphia_id, scientific_name=taxon.scientific_name)
    return {"taxon_id": str(taxon.id)}
