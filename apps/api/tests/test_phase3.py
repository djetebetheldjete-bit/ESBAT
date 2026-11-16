"""Phase 3 : Evolutionary Intelligence (K2P, Neighbor-Joining), Evidence Vault, Hypothesis Generator, rapport PDF.
Les sources sont simulées avec des taxons et séquences fictifs (uniquement dans les tests)."""

import math

import pytest
from conftest import auth
from seqdata import BASE, OBS_CLOSE, OBS_FAR
from sqlalchemy import text
from test_phase2 import _drain, _observe, _setup, _user

from taxonomia.core.db import SessionLocal
from taxonomia.modules.evolution.engine import k2p


def test_k2p_formule_de_kimura():
    assert k2p(BASE, BASE) == (0.0, len(BASE))
    # une transition (A↔G) toutes les 10 positions, aucune transversion
    s = "".join(("G" if c == "A" else "A" if c == "G" else "C" if c == "T" else "T") if i % 10 == 5 else c
                for i, c in enumerate(BASE))
    d, n = k2p(BASE, s)
    p = 0.1
    assert n == len(BASE) and math.isclose(d, -0.5 * math.log(1 - 2 * p), rel_tol=1e-9)
    assert k2p(BASE[:200], BASE[:200])[0] is None  # recouvrement < 300 pb : non estimable


def test_arbre_de_distances_monophylie_et_placement(client, db):
    tok, a, b = _setup(client, db, occurrences=False)
    obs = _observe(client, tok, sequence=OBS_CLOSE)
    r = client.post("/api/evolution/trees", json={"title": "Testus", "taxon_ids": [a, b], "observation_ids": [obs]},
                    headers=auth(tok))
    assert r.status_code == 201, r.text
    res = r.json()["results"]
    assert res["leaves"] == 11 and res["newick"].endswith(";")
    mono = {m["species"]: m for m in res["monophyly"]}
    assert mono["Testus exemplaris"]["monophyletic"] and mono["Testus alter"]["monophyletic"]
    assert all(not c["incongruent"] for c in res["concordance"])
    assert "Testus exemplaris" in res["observations"][0]["nearest"][0]["label"]
    assert any("Kimura" in ref for ref in res["references"])
    assert "Testus" in client.get("/api/evolution/trees", headers=auth(tok)).json()["items"][0]["title"]
    # trop peu de séquences : refus explicite, pas d'arbre
    r = client.post("/api/evolution/trees", json={"title": "Vide", "taxon_ids": [], "observation_ids": [obs]},
                    headers=auth(tok))
    assert r.status_code == 422
    assert client.post("/api/evolution/trees", json={"title": "x", "taxon_ids": [a]}).status_code == 401


def _analyzed(client, db, tok, seq, taxon, blast=False):
    obs = _observe(client, tok, sequence=seq, proposed_taxon_id=taxon)
    client.post(f"/api/observations/{obs}/analyze", json={"blast": blast}, headers=auth(tok))
    _drain(db)
    return obs


def test_dossier_hypotheses_resultats_et_decision(client, db):
    tok, a, b = _setup(client, db)
    etu = _user(client, db, "etudiant")
    obs = _analyzed(client, db, tok, OBS_FAR, a, blast=True)
    raw = _observe(client, etu)  # jamais analysée
    r = client.post("/api/vault/dossiers", json={"title": "Spécimen divergent", "observation_ids": [obs, raw]},
                    headers=auth(etu))
    assert r.status_code == 201, r.text
    d = r.json()
    did = d["id"]
    assert d["ref"].startswith("VLT-") and len(d["observations"]) == 2 and d["analyses"]
    assert d["report"]["reviewed"] is False
    # observation non analysée : le générateur refuse de proposer
    g = client.post(f"/api/vault/dossiers/{did}/hypotheses/generate", json={"observation_id": raw},
                    headers=auth(etu)).json()
    assert g["created"] == 0 and g["reason"]
    g = client.post(f"/api/vault/dossiers/{did}/hypotheses/generate", json={"observation_id": obs},
                    headers=auth(etu)).json()
    kinds = [h["kind"] for h in g["dossier"]["hypotheses"]]
    assert g["created"] >= 2 and "non_sequencee" in kinds and "lignee_non_decrite" in kinds
    lignee = next(h for h in g["dossier"]["hypotheses"] if h["kind"] == "lignee_non_decrite")
    assert "pas une découverte confirmée" in lignee["statement"] + " ".join(lignee["missing"] + lignee["protocol"])
    again = client.post(f"/api/vault/dossiers/{did}/hypotheses/generate", json={"observation_id": obs},
                        headers=auth(etu)).json()
    assert again["created"] == 0 and again["skipped"] == g["created"]  # pas de doublons
    hid = lignee["id"]
    base = f"/api/vault/dossiers/{did}/hypotheses/{hid}"
    note = {"status": "soutenue", "note": "Décision après relecture des résultats."}
    assert client.post(f"{base}/status", json=note, headers=auth(etu)).status_code == 403  # étudiant
    rev = _user(client, db, "chercheur", "rev@example.org")
    assert client.post(f"{base}/status", json=note, headers=auth(rev)).status_code == 422  # aucun résultat
    r = client.post(f"{base}/results", json={"outcome": "contredit", "text": "Le 16S rattache le spécimen à une "
                                             "espèce décrite."}, headers=auth(etu))
    assert r.status_code == 201
    assert client.post(f"{base}/status", json=note, headers=auth(rev)).status_code == 422  # rien ne soutient
    r = client.post(f"{base}/status", json={"status": "refutee", "note": "Le second marqueur contredit."},
                    headers=auth(rev))
    assert r.status_code == 200
    h = next(x for x in r.json()["hypotheses"] if x["id"] == hid)
    assert h["status"] == "refutee" and h["results"][0]["outcome"] == "contredit"
    # références : DOI validé et normalisé
    bad = client.post(f"/api/vault/dossiers/{did}/references", json={"citation": "Article sans DOI valide",
                                                                     "doi": "pas-un-doi"}, headers=auth(etu))
    assert bad.status_code == 422
    r = client.post(f"/api/vault/dossiers/{did}/references",
                    json={"citation": "Kimura M. (1980) J. Mol. Evol. 16:111-120",
                          "doi": "https://doi.org/10.1007/BF01731581"}, headers=auth(etu))
    assert r.json()["references"][0]["doi"] == "10.1007/BF01731581"
    view = r.json()
    assert [e["action"] for e in view["history"]][:2] == ["creation", "hypotheses_generees"]
    assert set(view["researchers"]) == {"Test"}
    lst = client.get("/api/vault/dossiers", headers=auth(etu)).json()
    assert lst[0]["hypotheses"] == len(kinds)
    assert client.get("/api/vault/dossiers").status_code == 401
    vis = _user(client, db, "visiteur")
    assert client.get("/api/vault/dossiers", headers=auth(vis)).status_code == 403
    assert client.get("/api/dashboard/summary").json()["indicators"]["dossiers"]["value"] == 1


def test_historiques_proteges_en_base(client, db):
    tok, a, b = _setup(client, db, occurrences=False)
    obs = _observe(client, tok)
    did = client.post("/api/vault/dossiers", json={"title": "Dossier", "observation_ids": [obs]},
                      headers=auth(tok)).json()["id"]
    for sql in ("UPDATE dossier_events SET action = 'x'", "DELETE FROM dossier_events",
                "UPDATE observation_events SET action = 'x'", "DELETE FROM observation_events"):
        with SessionLocal() as s, pytest.raises(Exception, match="Historique protégé"):
            s.execute(text(sql))
            s.commit()
    assert client.get(f"/api/vault/dossiers/{did}", headers=auth(tok)).json()["history"][0]["action"] == "creation"


def test_rapport_pdf_brouillon_puis_relu(client, db):
    tok, a, b = _setup(client, db, occurrences=False)
    obs = _analyzed(client, db, tok, OBS_CLOSE, a)
    did = client.post("/api/vault/dossiers", json={"title": "Identification étayée", "observation_ids": [obs],
                                                   "summary": "Spécimen proche à 99 % d'une espèce de référence."},
                      headers=auth(tok)).json()["id"]
    pdf = client.get(f"/api/vault/dossiers/{did}/report.pdf", headers=auth(tok))
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.post(f"/api/vault/dossiers/{did}/review", headers=auth(tok)).status_code == 403  # l'auteur
    rev = _user(client, db, "chercheur", "rev@example.org")
    r = client.post(f"/api/vault/dossiers/{did}/review", headers=auth(rev))
    assert r.status_code == 200 and r.json()["report"]["reviewed"] is True
    # tout ajout invalide la relecture
    client.post(f"/api/vault/dossiers/{did}/references", json={"citation": "Référence ajoutée après relecture"},
                headers=auth(tok))
    state = client.get(f"/api/vault/dossiers/{did}", headers=auth(tok)).json()["report"]
    assert state["reviewed"] is False and "nouvelle relecture" in state["label"]
    exp = client.get(f"/api/vault/dossiers/{did}/export.json", headers=auth(tok))
    assert exp.status_code == 200 and exp.json()["ref"].startswith("VLT-")
    # dossier clos : plus aucune modification
    assert client.post(f"/api/vault/dossiers/{did}/close", headers=auth(rev)).status_code == 200
    r = client.post(f"/api/vault/dossiers/{did}/references", json={"citation": "Encore une référence"},
                    headers=auth(tok))
    assert r.status_code == 409
