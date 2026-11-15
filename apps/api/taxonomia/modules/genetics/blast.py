"""Comparaison d'une séquence à toute la base nucléotidique de NCBI (BLAST, API d'URL).

Enchaînement (API d'URL documentée par NCBI, mêmes règles que Biopython NCBIWWW.qblast) :
  1. CMD=Put (POST) : PROGRAM=blastn, MEGABLAST=on, DATABASE, QUERY → page contenant « RID = … » et « RTOE = … » ;
  2. CMD=Get, FORMAT_OBJECT=SearchInfo : « Status=WAITING | READY | FAILED | UNKNOWN » ;
  3. CMD=Get, FORMAT_TYPE=XML : rapport lu avec Bio.Blast.NCBIXML.
Règles d'usage : au plus une requête toutes les 10 secondes, pas plus d'une interrogation par minute
pour un même RID, paramètres tool et email. Un seul worker doit donc lancer les BLAST.
"""

import io
import re
import time

from Bio.Blast import NCBIXML
from sqlalchemy.orm import Session

from taxonomia.core.config import get_settings
from taxonomia.modules.runs.service import RunRecorder
from taxonomia.modules.sources.http import SourceError, get_text, post_form

POLL_SECONDS = 60
FIRST_WAIT = 20
MAX_WAIT_SECONDS = 20 * 60
HITS = 25
sleep = time.sleep  # remplacé dans les tests


def _params(extra: dict) -> dict:
    s = get_settings()
    p = {"tool": "taxonomia-ai", **extra}
    if s.contact_email:
        p["email"] = s.contact_email
    return p


def run_blast(db: Session, rec: RunRecorder, sequence: str, database: str = "nt") -> list[dict]:
    url = get_settings().ncbi_blast
    page, meta = post_form(db, "blast", url, _params({
        "CMD": "Put", "PROGRAM": "blastn", "MEGABLAST": "on", "DATABASE": database, "QUERY": sequence,
        "HITLIST_SIZE": HITS}))
    rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra={**meta.as_input(), "step": "Put"})
    rid = re.search(r"RID = (\S+)", page or "")
    if not rid:
        raise SourceError("BLAST n'a pas renvoyé d'identifiant de recherche (RID).")
    rid = rid.group(1)
    rec.log(f"BLAST soumis : RID {rid} (base {database}).")
    waited, delay = 0, FIRST_WAIT
    while True:
        sleep(delay)
        waited += delay
        info, _ = get_text(db, "blast", url, _params({"CMD": "Get", "FORMAT_OBJECT": "SearchInfo", "RID": rid}),
                           use_cache=False)
        status = re.search(r"Status=(\w+)", info or "")
        status = status.group(1) if status else "UNKNOWN"
        if status == "READY":
            if "ThereAreHits=no" in (info or ""):
                rec.log("BLAST terminé : aucune séquence similaire.")
                return []
            break
        if status in ("FAILED", "UNKNOWN"):
            raise SourceError(f"La recherche BLAST {rid} a échoué ou a expiré (statut {status}).")
        if waited >= MAX_WAIT_SECONDS:
            raise SourceError(f"BLAST {rid} toujours en attente après {MAX_WAIT_SECONDS // 60} minutes.")
        delay = POLL_SECONDS
    xml, meta = get_text(db, "blast", url, _params({"CMD": "Get", "FORMAT_TYPE": "XML", "RID": rid}), use_cache=False)
    rec.add_input(meta.url, sha256=meta.sha256, nature="observation", extra={**meta.as_input(), "step": "Get"})
    try:
        report = NCBIXML.read(io.StringIO(xml or ""))
    except Exception as exc:  # noqa: BLE001 - format XML inattendu
        raise SourceError(f"Rapport BLAST illisible : {exc}") from exc
    q_len = report.query_length or len(sequence)
    hits = []
    for a in report.alignments[:HITS]:
        if not a.hsps:
            continue
        h = a.hsps[0]
        hits.append({"accession": a.accession, "title": a.hit_def[:300], "identity": h.identities / h.align_length,
                     "coverage": min(1.0, (h.query_end - h.query_start + 1) / q_len), "evalue": h.expect,
                     "url": f"https://www.ncbi.nlm.nih.gov/nuccore/{a.accession}"})
    rec.log(f"BLAST terminé : {len(hits)} correspondance(s).")
    return hits
