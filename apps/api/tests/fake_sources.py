"""Faux serveurs WoRMS et OBIS pour les tests (httpx.MockTransport), sans aucun appel réseau.

Les réponses reprennent la FORME documentée des API (noms de champs, codes 204, pagination),
avec des taxons volontairement fictifs (« Testus ») : ce ne sont pas des données de référence.
"""

import json

import httpx

VALID_ID, SYNONYM_ID, MISSING_ID = 990001, 990002, 990404
DATASETS = {"ds-1": "Jeu de données de test A", "ds-2": "Jeu de données de test B"}


def worms_record(aphia_id: int) -> dict | None:
    base = {"url": f"https://www.marinespecies.org/aphia.php?p=taxdetails&id={aphia_id}", "rank": "Species",
            "taxonRankID": 220, "kingdom": "Animalia", "phylum": "Chordata", "class": "Teleostei",
            "order": "Testiformes", "family": "Testidae", "genus": "Testus", "isMarine": 1, "isBrackish": 0,
            "isFreshwater": 0, "isTerrestrial": 0, "isExtinct": None, "match_type": "exact",
            "modified": "2024-01-01T00:00:00.000Z", "lsid": f"urn:lsid:marinespecies.org:taxname:{aphia_id}",
            "citation": "Citation de test"}
    if aphia_id == VALID_ID:
        return {**base, "AphiaID": VALID_ID, "scientificname": "Testus exemplaris", "authority": "(Auteur, 1900)",
                "status": "accepted", "unacceptreason": None, "valid_AphiaID": VALID_ID,
                "valid_name": "Testus exemplaris", "valid_authority": "(Auteur, 1900)"}
    if aphia_id == SYNONYM_ID:
        return {**base, "AphiaID": SYNONYM_ID, "scientificname": "Testus vetus", "authority": "Autre, 1850",
                "status": "unaccepted", "unacceptreason": "synonym", "valid_AphiaID": VALID_ID,
                "valid_name": "Testus exemplaris", "valid_authority": "(Auteur, 1900)"}
    return None


class FakeServers:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail: dict[str, int] = {}  # préfixe d'URL -> code HTTP à renvoyer
        self.occurrences = self._make_occurrences()

    @staticmethod
    def _make_occurrences() -> list[dict]:
        rows = []
        for i in range(25):
            rows.append({"id": f"occ-{i:04d}", "scientificName": "Testus exemplaris", "aphiaID": VALID_ID,
                         "decimalLongitude": -4.0 + i * 0.01, "decimalLatitude": 5.0 + i * 0.01,
                         "eventDate": f"2020-01-{1 + i % 28:02d}", "date_year": 2020, "minimumDepthInMeters": 10,
                         "maximumDepthInMeters": 20, "basisOfRecord": "HumanObservation",
                         "dataset_id": "ds-1" if i % 2 else "ds-2", "institutionCode": "TEST"})
        rows[3]["decimalLatitude"] = None  # sans coordonnées : ignorée
        rows[4]["occurrenceStatus"] = "absent"  # absence : ignorée
        rows[5]["decimalLongitude"] = 300  # coordonnée impossible : ignorée
        return rows

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(url)
        for prefix, code in self.fail.items():
            if prefix in url:
                return httpx.Response(code, text="erreur simulée")
        path = request.url.path
        q = request.url.params
        if path.startswith("/rest/"):
            return self._worms(path[len("/rest/"):], q)
        if path.startswith("/v3/"):
            return self._obis(path[len("/v3/"):], q)
        return httpx.Response(404)

    def _worms(self, path: str, q) -> httpx.Response:
        name, _, arg = path.partition("/")
        if name == "AphiaRecordsByName":
            if "testus" in arg.lower():
                return httpx.Response(200, json=[worms_record(VALID_ID), worms_record(SYNONYM_ID)])
            return httpx.Response(204)
        aphia = int(arg) if arg.isdigit() else -1
        rec = worms_record(aphia)
        if rec is None:
            return httpx.Response(204)
        if name == "AphiaRecordByAphiaID":
            return httpx.Response(200, json=rec)
        if name == "AphiaClassificationByAphiaID":
            return httpx.Response(200, json={"AphiaID": 2, "rank": "Kingdom", "scientificname": "Animalia", "child": {
                "AphiaID": 1821, "rank": "Phylum", "scientificname": "Chordata", "child": {
                    "AphiaID": aphia, "rank": "Species", "scientificname": rec["scientificname"], "child": None}}})
        if name == "AphiaSynonymsByAphiaID":
            if aphia == VALID_ID and q.get("offset") == "1":
                return httpx.Response(200, json=[{**worms_record(SYNONYM_ID)}])
            return httpx.Response(204)
        if name == "AphiaVernacularsByAphiaID":
            if aphia == VALID_ID:
                return httpx.Response(200, json=[{"vernacular": "poisson de test", "language_code": "FRA",
                                                  "language": "French"}])
            return httpx.Response(204)
        return httpx.Response(400)

    def _obis(self, path: str, q) -> httpx.Response:
        if path == "occurrence":
            rows = [r for r in self.occurrences if r["aphiaID"] == int(q.get("taxonid", -1))]
            after = q.get("after")
            if after:
                ids = [r["id"] for r in rows]
                rows = rows[ids.index(after) + 1:]
            size = int(q.get("size", 10))
            return httpx.Response(200, content=json.dumps(
                {"total": len([r for r in self.occurrences if r["aphiaID"] == int(q.get("taxonid", -1))]),
                 "results": rows[:size]}).encode())
        if path.startswith("dataset/"):
            ds = path.split("/", 1)[1]
            if ds in DATASETS:
                return httpx.Response(200, json={"total": 1, "results": [{"id": ds, "title": DATASETS[ds]}]})
            return httpx.Response(404)
        return httpx.Response(404)
