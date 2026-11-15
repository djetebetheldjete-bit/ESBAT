"""Import de séquences de référence COI depuis GenBank (NCBI E-utilities) et BOLD (API du portail v5).

NCBI : esearch (JSON) puis efetch (FASTA). Documentation : https://www.ncbi.nlm.nih.gov/books/NBK25497/
       Débit : 3 requêtes/s sans clé, 10 avec NCBI_API_KEY ; paramètres tool et email transmis.
BOLD : même enchaînement que le client officiel BOLDconnectR : query/preprocessor (résolution des
       termes) → query (jeton query_id) → documents/{query_id}/download (TSV au standard BCDM).
       Documentation : https://boldsystems.org/?p=21743 ; champs BCDM : github.com/boldsystems-central/BCDM

Le nom (espèce ou genre) est interrogé tel quel ; chaque séquence garde le nom sous lequel elle a
été déposée. Un dépôt mal identifié chez le fournisseur reste possible : c'est une limite affichée.
"""

import csv
import io
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.core.config import get_settings
from taxonomia.modules.genetics.models import ReferenceSequence
from taxonomia.modules.genetics.sequences import parse_fasta
from taxonomia.modules.runs.service import RunRecorder
from taxonomia.modules.sources.http import SourceError, get_json, get_text
from taxonomia.modules.taxonomy.models import Taxon

COI_TERM = ('(COI[Gene] OR COX1[Gene] OR "cytochrome c oxidase subunit I"[Title] '
            'OR "cytochrome oxidase subunit 1"[Title]) AND 200:3000[SLEN]')
BOLD_FIELDS = "processid,species,bin_uri,marker_code,nuc,coord,country/ocean,insdc_acs"
COI_MARKERS = {"COI-5P", "COI-3P", "COI"}


def _ncbi_params(extra: dict) -> dict:
    s = get_settings()
    p = {"tool": "taxonomia-ai", **extra}
    if s.contact_email:
        p["email"] = s.contact_email
    if s.ncbi_api_key:
        p["api_key"] = s.ncbi_api_key
    return p


def _name_from_header(header: str) -> str:
    words = header.split()[1:]
    if words and words[0].rstrip(":").upper() == "UNVERIFIED":
        words = words[1:]
    return " ".join(words[:2]) if len(words) >= 2 else (words[0] if words else "")


def _taxon_for(db: Session, name: str) -> Taxon | None:
    return db.scalar(select(Taxon).where(Taxon.scientific_name == name))


def _upsert(db: Session, rec: RunRecorder, source_key: str, accession: str, **fields) -> bool:
    row = db.scalar(select(ReferenceSequence).where(ReferenceSequence.source_key == source_key,
                                                    ReferenceSequence.accession == accession))
    created = row is None
    if created:
        row = ReferenceSequence(source_key=source_key, accession=accession)
        db.add(row)
    for k, v in fields.items():
        setattr(row, k, v)
    row.length = len(row.sequence)
    row.taxon_id = (_taxon_for(db, row.scientific_name).id if _taxon_for(db, row.scientific_name) else None)
    row.run_id = rec.run.id
    row.fetched_at = datetime.now(UTC)
    return created


def import_ncbi(db: Session, rec: RunRecorder, name: str, limit: int) -> dict:
    s = get_settings()
    body, meta = get_json(db, "ncbi", f"{s.ncbi_eutils}/esearch.fcgi", _ncbi_params(
        {"db": "nucleotide", "term": f'"{name}"[Organism] AND {COI_TERM}', "retmax": limit, "retmode": "json"}))
    rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra=meta.as_input())
    result = body.get("esearchresult") if isinstance(body, dict) else None
    if not isinstance(result, dict):
        raise SourceError("Réponse NCBI inattendue (esearchresult absent).")
    ids = [i for i in result.get("idlist", []) if str(i).isdigit()][:limit]
    total = int(result.get("count", 0) or 0)
    if not ids:
        return {"source": "ncbi", "available": total, "received": 0, "created": 0}
    created = received = 0
    for start in range(0, len(ids), 100):
        chunk = ids[start:start + 100]
        text, meta = get_text(db, "ncbi", f"{s.ncbi_eutils}/efetch.fcgi", _ncbi_params(
            {"db": "nucleotide", "id": ",".join(chunk), "rettype": "fasta", "retmode": "text"}))
        rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra=meta.as_input())
        for header, seq in parse_fasta(text or ""):
            if not header or len(seq) < 100:
                continue
            accession = header.split()[0]
            received += 1
            created += _upsert(db, rec, "ncbi", accession, scientific_name=_name_from_header(header) or name,
                               marker="COI", title=header[:1000], sequence=seq,
                               url=f"https://www.ncbi.nlm.nih.gov/nuccore/{accession}")
    db.flush()
    return {"source": "ncbi", "available": total, "received": received, "created": created}


def _coord(value: str | None) -> tuple[float | None, float | None]:
    nums = re.findall(r"-?\d+(?:\.\d+)?", value or "")
    if len(nums) >= 2:
        lat, lon = float(nums[0]), float(nums[1])
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon
    return None, None


def import_bold(db: Session, rec: RunRecorder, name: str, limit: int) -> dict:
    s = get_settings()
    api = s.bold_api.rstrip("/")
    pre, meta = get_json(db, "bold", f"{api}/query/preprocessor", {"query": f"tax:{name}"})
    rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra=meta.as_input())
    terms = [t.get("matched") for t in (pre or {}).get("successful_terms", []) if isinstance(t, dict)]
    terms = [t.split(",")[0] for t in terms if t]
    if not terms:
        return {"source": "bold", "available": 0, "received": 0, "created": 0,
                "note": f"BOLD ne reconnaît pas le nom « {name} »."}
    q, meta = get_json(db, "bold", f"{api}/query", {"query": ";".join(terms), "extent": "full"}, use_cache=False)
    rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra=meta.as_input())
    qid = (q or {}).get("query_id") if isinstance(q, dict) else None
    if not qid:
        raise SourceError("Réponse BOLD inattendue (query_id absent).")
    text, meta = get_text(db, "bold", f"{api}/documents/{qid}/download", {"format": "tsv", "fields": BOLD_FIELDS},
                          use_cache=False)
    rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra=meta.as_input())
    rows = list(csv.DictReader(io.StringIO(text or ""), delimiter="\t"))
    received = created = 0
    for r in rows:
        seq = re.sub(r"[^ACGTRYSWKMBDHVN]", "", (r.get("nuc") or "").upper())
        if (r.get("marker_code") or "") not in COI_MARKERS or len(seq) < 100 or not r.get("processid"):
            continue
        if received >= limit:
            break
        received += 1
        lat, lon = _coord(r.get("coord"))
        created += _upsert(db, rec, "bold", r["processid"], scientific_name=(r.get("species") or "").strip() or name,
                           marker=r.get("marker_code"), sequence=seq, bin_uri=r.get("bin_uri") or None,
                           country=(r.get("country/ocean") or None), latitude=lat, longitude=lon,
                           genbank_accession=r.get("insdc_acs") or None,
                           url=f"https://portal.boldsystems.org/record/{r['processid']}")
    db.flush()
    return {"source": "bold", "available": len(rows), "received": received, "created": created}


def import_references(db: Session, rec: RunRecorder, name: str, sources: list[str]) -> dict:
    """Interroge chaque source ; l'échec d'une source est consigné sans annuler l'autre."""
    limit = get_settings().max_reference_sequences
    out = {}
    for src, fn in (("ncbi", import_ncbi), ("bold", import_bold)):
        if src not in sources:
            continue
        try:
            out[src] = fn(db, rec, name, limit)
            rec.log(f"{src.upper()} : {out[src]['received']} séquence(s) COI reçue(s) pour « {name} ».")
        except SourceError as exc:
            out[src] = {"source": src, "error": str(exc)}
            rec.log(f"{src.upper()} : échec, {exc}")
    if all("error" in v for v in out.values()):
        raise SourceError("Aucune source de séquences n'a répondu : " + " ; ".join(v["error"] for v in out.values()))
    return out


def run_import(db: Session, rec: RunRecorder) -> dict:
    """Point d'entrée des exécutions « genetics.references »."""
    p = rec.run.params
    res = import_references(db, rec, p["name"], p.get("sources") or ["ncbi", "bold"])
    rec.set_outputs(name=p["name"], results=res)
    return res
