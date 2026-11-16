"""Catalogue : WoRMS (recherche, import), OBIS (occurrences), floutage, état des sources, tableau de bord."""

from conftest import auth, login, make_user
from fake_sources import MISSING_ID, SYNONYM_ID, VALID_ID
from sqlalchemy import func, select

from taxonomia.modules.runs.models import Run
from taxonomia.modules.sources.models import SourceCall
from taxonomia.modules.taxonomy.models import Occurrence, Taxon
from taxonomia.worker import process_one


def _token(client, db, role="taxonomiste", email=None):
    email = email or f"{role}@example.org"
    make_user(db, email=email, role=role)
    return login(client, email)


def _import(client, token, aphia=VALID_ID):
    r = client.post("/api/taxa/import", json={"aphia_id": aphia}, headers=auth(token))
    assert r.status_code == 201, r.text
    return r.json()["taxon_id"]


def test_recherche_worms_connexion_requise_et_cache(client, db, fake_sources):
    assert client.get("/api/worms/search", params={"q": "Testus"}).status_code == 401
    tok = _token(client, db, "etudiant")
    r = client.get("/api/worms/search", params={"q": "Testus"}, headers=auth(tok))
    assert r.status_code == 200
    names = {x["scientific_name"]: x for x in r.json()["results"]}
    assert names["Testus vetus"]["status"] == "unaccepted" and not names["Testus exemplaris"]["in_catalog"]
    client.get("/api/worms/search", params={"q": "Testus"}, headers=auth(tok))
    assert len([c for c in fake_sources.calls if "AphiaRecordsByName" in c]) == 1  # 2e appel servi par le cache
    assert db.scalar(select(func.count()).where(SourceCall.from_cache.is_(True))) == 1
    empty = client.get("/api/worms/search", params={"q": "Inexistant"}, headers=auth(tok)).json()
    assert empty["results"] == []  # 204 de WoRMS = aucun résultat, pas une erreur


def test_import_worms_fiche_complete_et_tracee(client, db):
    tok = _token(client, db)
    tid = _import(client, tok)
    t = client.get(f"/api/taxa/{tid}").json()
    assert t["scientific_name"] == "Testus exemplaris" and t["status"] == "accepted"
    assert [c["rank"] for c in t["classification"]] == ["Kingdom", "Phylum", "Species"]
    assert t["synonyms"][0]["name"] == "Testus vetus" and t["vernaculars"][0]["name"] == "poisson de test"
    assert t["habitat"]["marine"] is True and t["provenance"]["worms"]["sha256"]
    run = db.scalar(select(Run).where(Run.kind == "worms.import"))
    assert run.status == "reussie" and len(run.inputs) == 4 and all(i["sha256"] for i in run.inputs)


def test_nom_non_valide_importe_aussi_le_nom_valide(client, db):
    tok = _token(client, db)
    tid = _import(client, tok, SYNONYM_ID)
    t = client.get(f"/api/taxa/{tid}").json()
    assert t["status"] == "unaccepted" and t["valid_taxon"]["scientific_name"] == "Testus exemplaris"
    assert db.scalar(select(func.count(Taxon.id))) == 2


def test_import_refuse_aux_roles_non_habilites_et_aphia_inconnu(client, db):
    for role in ("etudiant", "visiteur"):
        tok = _token(client, db, role)
        assert client.post("/api/taxa/import", json={"aphia_id": VALID_ID}, headers=auth(tok)).status_code == 403
    tok = _token(client, db, "chercheur")
    r = client.post("/api/taxa/import", json={"aphia_id": MISSING_ID}, headers=auth(tok))
    assert r.status_code == 502 and "Aucune fiche WoRMS" in r.json()["detail"]
    assert db.scalar(select(Run.status).where(Run.kind == "worms.import")) == "echouee"
    assert db.scalar(select(func.count(Taxon.id))) == 0  # rien d'inventé


def test_occurrences_obis_pagination_et_filtrage(client, db, fake_sources, monkeypatch):
    import taxonomia.modules.taxonomy.obis as obis
    monkeypatch.setattr(obis, "PAGE_SIZE", 10)
    tok = _token(client, db)
    tid = _import(client, tok)
    r = client.post(f"/api/taxa/{tid}/occurrences/import", json={"max_records": 100}, headers=auth(tok))
    assert r.status_code == 202
    assert client.post(f"/api/taxa/{tid}/occurrences/import", json={"max_records": 100},
                       headers=auth(tok)).status_code == 409  # déjà en file
    assert process_one(db)
    run = db.get(Run, r.json()["run_id"])
    db.refresh(run)
    assert run.status == "reussie", run.error
    assert run.outputs["received"] == 25 and run.outputs["skipped"] == 3 and run.outputs["created"] == 22
    assert run.outputs["total_at_source"] == 25 and not run.outputs["truncated"]
    assert len([c for c in fake_sources.calls if "/v3/occurrence" in c]) == 3  # pages de 10 avec « after »
    fc = client.get(f"/api/taxa/{tid}/occurrences").json()
    assert len(fc["features"]) == 22 and fc["meta"]["blurred"] is False
    names = {f["properties"]["dataset_name"] for f in fc["features"]}
    assert names == {"Jeu de données de test A", "Jeu de données de test B"}
    detail = client.get(f"/api/taxa/{tid}").json()
    assert detail["occurrences"] == 22 and detail["obis_total_records"] == 25
    assert detail["occurrence_stats"]["depth_min_m"] == 10


def test_plafond_d_import_obis(client, db):
    tok = _token(client, db)
    tid = _import(client, tok)
    r = client.post(f"/api/taxa/{tid}/occurrences/import", json={"max_records": 50_000}, headers=auth(tok))
    assert r.status_code == 422 and "GeoParquet" in r.json()["detail"]


def test_espece_sensible_coordonnees_floutees(client, db):
    tok = _token(client, db)
    tid = _import(client, tok)
    client.post(f"/api/taxa/{tid}/occurrences/import", json={"max_records": 100}, headers=auth(tok))
    process_one(db)
    assert client.patch(f"/api/taxa/{tid}/sensitivity", json={"sensitive": True},
                        headers=auth(tok)).status_code == 422  # motif obligatoire
    etu = _token(client, db, "etudiant")
    assert client.patch(f"/api/taxa/{tid}/sensitivity", json={"sensitive": True, "reason": "x"},
                        headers=auth(etu)).status_code == 403
    r = client.patch(f"/api/taxa/{tid}/sensitivity", json={"sensitive": True, "reason": "Catégorie UICN EN (test)"},
                     headers=auth(tok))
    assert r.status_code == 200
    anon = client.get(f"/api/taxa/{tid}/occurrences").json()
    assert anon["meta"]["blurred"] is True and len(anon["features"]) == 1  # toutes dans la même cellule de 1°
    assert anon["features"][0]["geometry"]["coordinates"] == [-3.5, 5.5]
    assert "id" not in anon["features"][0]["properties"]
    student = client.get(f"/api/taxa/{tid}/occurrences", headers=auth(etu)).json()
    assert student["meta"]["blurred"] is True
    precise = client.get(f"/api/taxa/{tid}/occurrences", headers=auth(tok)).json()
    assert precise["meta"]["blurred"] is False and len(precise["features"]) == 22


def test_erreurs_des_sources_journalisees(client, db, fake_sources):
    tok = _token(client, db)
    fake_sources.fail["/rest/"] = 503
    r = client.post("/api/taxa/import", json={"aphia_id": VALID_ID}, headers=auth(tok))
    assert r.status_code == 502 and "WORMS a répondu 503" in r.json()["detail"]
    fake_sources.fail["/rest/"] = 429
    r = client.get("/api/worms/search", params={"q": "Testus"}, headers=auth(tok))
    assert r.status_code == 502 and "limite le nombre de requêtes" in r.json()["detail"]
    worms = next(s for s in client.get("/api/sources").json() if s["key"] == "worms")
    assert worms["state"] == "erreur" and worms["calls_24h"] == 2 and worms["successful_calls_24h"] == 0


def test_tableau_de_bord_vide_puis_rempli(client, db):
    d = client.get("/api/dashboard/summary").json()
    ind = d["indicators"]
    assert ind["taxa"]["value"] == 0 and ind["occurrences"]["value"] == 0
    assert ind["candidates"]["value"] == 0
    assert ind["dossiers"]["value"] == 0 and ind["missions"]["value"] == 0 and ind["samples"]["value"] == 0
    assert d["distribution"]["cells"] == [] and d["activity"] == []
    states = {s["key"]: s["state"] for s in d["sources"]}
    assert states["worms"] == "jamais_appelee" and states["gbif"] == "jamais_appelee"

    tok = _token(client, db)
    tid = _import(client, tok)
    client.post(f"/api/taxa/{tid}/occurrences/import", json={"max_records": 100}, headers=auth(tok))
    process_one(db)
    d = client.get("/api/dashboard/summary").json()
    assert d["indicators"]["accepted_species"]["value"] == 1 and d["indicators"]["occurrences"]["value"] == 22
    assert sum(c["count"] for c in d["distribution"]["cells"]) == 22
    assert {a["kind"] for a in d["activity"]} == {"worms.import", "obis.occurrences"}
    assert {s["key"]: s["state"] for s in d["sources"]}["obis"] == "ok"
    assert d["alerts"] == []


def test_catalogue_public_recherche(client, db):
    tok = _token(client, db)
    _import(client, tok)
    r = client.get("/api/taxa", params={"q": "testidae"}).json()
    assert r["total"] == 1 and r["items"][0]["vernacular"] == "poisson de test"
    assert client.get("/api/taxa", params={"q": "zzz"}).json()["total"] == 0
    assert db.scalar(select(func.count(Occurrence.id))) == 0


def test_admin_sources_sans_secret(client, db, monkeypatch):
    monkeypatch.setenv("NCBI_API_KEY", "secret-ne-doit-pas-sortir")
    from taxonomia.core.config import get_settings
    get_settings.cache_clear()
    try:
        tok = _token(client, db, "admin")
        r = client.get("/api/admin/sources", headers=auth(tok))
        assert r.status_code == 200 and "secret-ne-doit-pas-sortir" not in r.text
        ncbi = next(s for s in r.json() if s["key"] == "ncbi")
        assert ncbi["configured"] is True and ncbi["credentials"] == ["NCBI_API_KEY"]
    finally:
        get_settings.cache_clear()


def test_grille_des_occurrences(client, db):
    tok = _token(client, db)
    tid = _import(client, tok)
    client.post(f"/api/taxa/{tid}/occurrences/import", json={"max_records": 100}, headers=auth(tok))
    process_one(db)
    g = client.get("/api/occurrences/grid", params={"cell": 5}).json()
    assert g["cells"] == [{"lon": -5.0, "lat": 5.0, "count": 22, "taxa": 1}]
    assert client.get("/api/occurrences/grid", params={"cell": 1}).status_code == 422  # jamais plus fin que 2°
