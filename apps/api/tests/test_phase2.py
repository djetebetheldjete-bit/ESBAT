"""Phase 2 : séquences de référence (GenBank, BOLD), GBIF, FathomNet, Multi-Sense, Unknown Life Radar,
Species Difference. Toutes les sources sont simulées avec des taxons et séquences fictifs."""

from conftest import auth, login, make_user
from fake_sources import ALTER_ID, VALID_ID
from seqdata import OBS_CLOSE, OBS_FAR, STOPPY
from sqlalchemy import func, select

from taxonomia.modules.genetics.models import ReferenceSequence
from taxonomia.modules.observations.models import RadarCandidate
from taxonomia.modules.runs.models import Run
from taxonomia.worker import process_one


def _user(client, db, role, email=None):
    email = email or f"{role}@example.org"
    make_user(db, email=email, role=role)
    return login(client, email)


def _import(client, tok, aphia):
    r = client.post("/api/taxa/import", json={"aphia_id": aphia}, headers=auth(tok))
    assert r.status_code == 201, r.text
    return r.json()["taxon_id"]


def _drain(db):
    while process_one(db):
        pass


def _setup(client, db, occurrences=True):
    tok = _user(client, db, "taxonomiste")
    a, b = _import(client, tok, VALID_ID), _import(client, tok, ALTER_ID)
    if occurrences:
        client.post(f"/api/taxa/{a}/occurrences/import", json={"max_records": 100}, headers=auth(tok))
    for t in (a, b):
        r = client.post(f"/api/taxa/{t}/references/import", json={}, headers=auth(tok))
        assert r.status_code == 202, r.text
    _drain(db)
    return tok, a, b


def test_sequences_de_reference_ncbi_et_bold(client, db):
    tok, a, b = _setup(client, db, occurrences=False)
    refs = client.get(f"/api/taxa/{a}/references").json()
    assert refs["by_source"] == {"ncbi": 3, "bold": 2} and refs["total"] == 5
    assert refs["items"][0]["url"]
    run = db.scalar(select(Run).where(Run.kind == "genetics.references", Run.params["name"].astext == "Testus alter"))
    assert run.status == "reussie" and all(i["sha256"] for i in run.inputs)
    bold = db.scalar(select(ReferenceSequence).where(ReferenceSequence.accession == "TSTB003-20"))
    assert bold.latitude == -10.0 and bold.longitude == 40.0 and bold.bin_uri
    fasta = client.get(f"/api/taxa/{b}/references.fasta", headers=auth(tok)).text
    assert fasta.count(">") == 5
    assert client.get(f"/api/taxa/{b}/references.fasta").status_code == 401


def test_gbif_correspondance_et_occurrences(client, db):
    tok = _user(client, db, "chercheur")
    a = _import(client, tok, VALID_ID)
    m = client.get(f"/api/taxa/{a}/gbif").json()
    assert m["match_type"] == "EXACT" and m["usage_key"] == 4242
    r = client.post(f"/api/taxa/{a}/gbif/import", json={"max_records": 5}, headers=auth(tok))
    assert r.status_code == 202
    _drain(db)
    run = db.get(Run, r.json()["run_id"])
    db.refresh(run)
    assert run.status == "reussie", run.error
    assert run.outputs["received"] == 5 and run.outputs["truncated"] and "doublons" in run.outputs["note"]


def test_images_fathomnet_sans_adresse_des_contributeurs(client, db):
    tok = _user(client, db, "chercheur")
    a = _import(client, tok, VALID_ID)
    r = client.get(f"/api/taxa/{a}/images")
    assert r.status_code == 200 and "ne-pas-afficher" not in r.text
    body = r.json()
    assert body["annotations"] == 3 and len(body["images"]) == 2 and body["images"][0]["boxes"][0]["width"] == 100


def _observe(client, tok, **kw):
    payload = {"title": "Spécimen de test", "latitude": 5.1, "longitude": -4.0, "depth_m": 15,
               "morphology": [{"trait": "longueur totale", "value": "12", "unit": "cm"}], **kw}
    r = client.post("/api/observations", json=payload, headers=auth(tok))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_multisense_identification_etayee(client, db):
    tok, a, b = _setup(client, db)
    etu = _user(client, db, "etudiant")
    obs = _observe(client, etu, sequence=">specimen 1\n" + OBS_CLOSE, proposed_taxon_id=a)
    r = client.post(f"/api/observations/{obs}/analyze", json={}, headers=auth(etu))
    assert r.status_code == 202
    _drain(db)
    d = client.get(f"/api/observations/{obs}", headers=auth(etu)).json()
    res = d["analysis"]["results"]
    best = res["candidates"][0]
    assert best["name"] == "Testus exemplaris" and best["level"] == "etayee"
    lines = {ln["key"]: ln for ln in best["lines"]}
    assert lines["adn"]["result"] == "soutient" and lines["adn"]["best_identity"] >= 0.98
    assert lines["repartition"]["result"] == "compatible" and lines["profondeur"]["result"] == "compatible"
    assert lines["images"]["result"] == "non_evalue" and lines["morphologie"]["result"] == "non_evalue"
    alter = next(c for c in res["candidates"] if c["name"] == "Testus alter")
    assert alter["level"] == "contredite"
    assert "taxonomiste" in res["verdict"] and not res["radar"]["flagged"]
    assert any("images" in m for m in res["missing_data"])
    assert d["status"] == "analysee"


def test_identification_validee_par_un_autre_taxonomiste(client, db):
    tok, a, b = _setup(client, db, occurrences=False)
    obs = _observe(client, tok, proposed_taxon_id=a)
    r = client.post(f"/api/observations/{obs}/identify", json={"taxon_id": a, "note": "Examen des photos et mesures."},
                    headers=auth(tok))
    assert r.status_code == 403  # l'auteur ne valide pas sa propre observation
    other = _user(client, db, "taxonomiste", "t2@example.org")
    r = client.post(f"/api/observations/{obs}/identify", json={"taxon_id": a, "note": "Examen des photos et mesures."},
                    headers=auth(other))
    assert r.status_code == 200 and r.json()["status"] == "identifiee"
    assert client.patch(f"/api/observations/{obs}", json={"title": "Changement"}, headers=auth(tok)).status_code == 409
    hist = client.get(f"/api/observations/{obs}", headers=auth(tok)).json()["history"]
    assert [h["action"] for h in hist] == ["creation", "identification"]


def test_radar_observation_divergente(client, db):
    tok, a, b = _setup(client, db)
    obs = _observe(client, tok, sequence=OBS_FAR, proposed_taxon_id=a)
    client.post(f"/api/observations/{obs}/analyze", json={"blast": True}, headers=auth(tok))
    _drain(db)
    d = client.get(f"/api/observations/{obs}", headers=auth(tok)).json()
    res = d["analysis"]["results"]
    assert res["blast_hits"][0]["accession"] == "TS000001" and d["status"] == "a_verifier"
    assert all(c["level"] in ("contredite", "incertaine", "insuffisante", "compatible") for c in res["candidates"])
    radar = d["radar"]
    checks = {c["key"]: c["result"] for c in radar["checks"]}
    assert checks["qualite"] == "ecartee" and checks["traduction"] == "ecartee" and checks["references"] == "ecartee"
    assert checks["intraspecifique"] == "ecartee" and checks["second_marqueur"] == "non_testee"
    assert radar["level"] == "N2" and "pas une nouvelle espèce" in radar["level_reason"]
    lst = client.get("/api/radar", headers=auth(tok)).json()
    assert lst["total"] == 1 and "n'est pas une nouvelle espèce" in lst["rule"]
    dash = client.get("/api/dashboard/summary").json()
    assert dash["indicators"]["candidates"]["value"] == 1
    # relecture : jamais par l'auteur, et « confirmé » réservé au niveau N2
    cid = radar["id"]
    review = {"status": "confirme", "note": "Écart vérifié sur chromatogramme."}
    assert client.post(f"/api/radar/{cid}/review", json=review, headers=auth(tok)).status_code == 403
    rev = _user(client, db, "chercheur", "rev@example.org")
    r = client.post(f"/api/radar/{cid}/review", json=review, headers=auth(rev))
    assert r.status_code == 200 and r.json()["review"]["status"] == "confirme"


def test_radar_artefact_pseudogene(client, db):
    tok, a, b = _setup(client, db, occurrences=False)
    obs = _observe(client, tok, sequence=STOPPY, proposed_taxon_id=a)
    client.post(f"/api/observations/{obs}/analyze", json={}, headers=auth(tok))
    _drain(db)
    c = db.scalar(select(RadarCandidate))
    assert c.level == "N0" and any(ch["key"] == "traduction" and ch["result"] == "artefact_possible" for ch in c.checks)


def test_observation_validation_des_saisies(client, db):
    tok = _user(client, db, "chercheur")
    bad = [{"title": "x"}, {"title": "Test", "latitude": 5.0},
           {"title": "Test", "sequence": "ACGT"}, {"title": "Test", "sequence": "ACGTXZ" * 30},
           {"title": "Test", "file_ids": ["00000000-0000-0000-0000-000000000000"]},
           {"title": "Test", "observed_on": "2999-01-01"}]
    for p in bad:
        assert client.post("/api/observations", json=p, headers=auth(tok)).status_code == 422, p
    vis = _user(client, db, "visiteur")
    assert client.post("/api/observations", json={"title": "Test"}, headers=auth(vis)).status_code == 403
    obs = _observe(client, tok)
    r = client.post(f"/api/observations/{obs}/analyze", json={"blast": True}, headers=auth(tok))
    assert r.status_code == 422  # pas de séquence
    client.post(f"/api/observations/{obs}/analyze", json={}, headers=auth(tok))
    _drain(db)
    res = client.get(f"/api/observations/{obs}", headers=auth(tok)).json()["analysis"]["results"]
    assert res["candidates"] == [] and res["verdict"].startswith("Données insuffisantes")


def test_species_difference(client, db):
    tok, a, b = _setup(client, db)
    r = client.post("/api/difference", json={"taxon_a": a, "taxon_b": b}, headers=auth(tok))
    assert r.status_code == 201, r.text
    res = r.json()["results"]
    g = res["genetics"]
    assert g["available"] and g["references"] == {"a": 5, "b": 5}
    assert g["gap"] > 0 and "Écart génétique présent" in g["verdict"]
    assert res["classification"]["shared"]["rank"] == "Phylum"
    assert res["distribution"]["available"] is False and res["morphology"]["available"] is False
    again = client.get(f"/api/difference/{r.json()['run_id']}", headers=auth(tok)).json()
    assert again["results"]["kind"] == "difference"
    assert client.post("/api/difference", json={"taxon_a": a, "taxon_b": a}, headers=auth(tok)).status_code == 422
    assert db.scalar(select(func.count(Run.id)).where(Run.kind == "difference.comparison")) == 1


def test_cle_ncbi_jamais_conservee(client, db, monkeypatch):
    from taxonomia.core.config import get_settings
    from taxonomia.modules.sources.models import SourceCache, SourceCall

    monkeypatch.setattr(get_settings(), "ncbi_api_key", "CLE-SECRETE-123")
    tok, a, b = _setup(client, db, occurrences=False)
    urls = [c.url for c in db.scalars(select(SourceCall).where(SourceCall.source_key == "ncbi"))]
    urls += [c.url for c in db.scalars(select(SourceCache).where(SourceCache.source_key == "ncbi"))]
    runs = [str(r.inputs) for r in db.scalars(select(Run).where(Run.kind == "genetics.references"))]
    assert urls and all("CLE-SECRETE-123" not in u for u in urls + runs)
    assert any("api_key=%2A%2A%2A" in u or "api_key=***" in u for u in urls)
