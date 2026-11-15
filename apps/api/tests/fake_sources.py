"""Faux serveurs WoRMS et OBIS pour les tests (httpx.MockTransport), sans aucun appel réseau.

Les réponses reprennent la FORME documentée des API (noms de champs, codes 204, pagination),
avec des taxons volontairement fictifs (« Testus ») : ce ne sont pas des données de référence.
"""

import json
from urllib.parse import parse_qs

import httpx
from seqdata import ALTER, EXEMPLARIS

VALID_ID, SYNONYM_ID, MISSING_ID, ALTER_ID = 990001, 990002, 990404, 990003
BLAST_XML = open(__file__.replace("fake_sources.py", "blast_template.xml")).read()
# Séquences de référence fictives : GenBank et BOLD, pour deux espèces du genre « Testus »
NCBI_RECORDS = {"9001": ("TS000101.1", "Testus exemplaris", EXEMPLARIS[0]),
                "9002": ("TS000102.1", "Testus exemplaris", EXEMPLARIS[1]),
                "9003": ("TS000103.1", "Testus exemplaris", EXEMPLARIS[2]),
                "9004": ("TS000201.1", "Testus alter", ALTER[0]),
                "9005": ("TS000202.1", "Testus alter", ALTER[1])}
BOLD_RECORDS = [("TSTB001-20", "Testus exemplaris", EXEMPLARIS[3], "[5.1, -4.2]"),
                ("TSTB002-20", "Testus exemplaris", EXEMPLARIS[4], "[5.3, -3.9]"),
                ("TSTB003-20", "Testus alter", ALTER[2], "[-10.0, 40.0]"),
                ("TSTB004-20", "Testus alter", ALTER[3], ""),
                ("TSTB005-20", "Testus alter", ALTER[4], "[-12.0, 45.0]")]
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
    if aphia_id == ALTER_ID:
        return {**base, "AphiaID": ALTER_ID, "scientificname": "Testus alter", "authority": "Autre, 1950",
                "status": "accepted", "unacceptreason": None, "valid_AphiaID": ALTER_ID,
                "valid_name": "Testus alter", "valid_authority": "Autre, 1950"}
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
        self.blast_polls = 0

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
        host = request.url.host
        if host == "api.gbif.org":
            return self._gbif(path, q)
        if host == "eutils.ncbi.nlm.nih.gov":
            return self._ncbi(path, q)
        if host == "blast.ncbi.nlm.nih.gov":
            return self._blast(request)
        if host == "portal.boldsystems.org":
            return self._bold(path, q)
        if host == "database.fathomnet.org":
            return self._fathomnet(path)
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

    # --- GBIF ---------------------------------------------------------------------------------------
    def _gbif(self, path: str, q) -> httpx.Response:
        if path == "/v1/species/match":
            if q.get("name", "").startswith("Testus"):
                return httpx.Response(200, json={"usageKey": 4242, "scientificName": q["name"] + " (Auteur, 1900)",
                                                 "matchType": "EXACT", "confidence": 99, "status": "ACCEPTED",
                                                 "rank": "SPECIES", "family": "Testidae"})
            return httpx.Response(200, json={"matchType": "NONE", "confidence": 100})
        if path == "/v1/occurrence/search":
            offset, limit = int(q.get("offset", 0)), int(q.get("limit", 20))
            rows = [{"key": 7000 + i, "scientificName": "Testus exemplaris", "decimalLatitude": -2.0 + i * 0.1,
                     "decimalLongitude": 8.0, "eventDate": "2019-05-01", "year": 2019, "depth": 30.0,
                     "basisOfRecord": "PRESERVED_SPECIMEN", "datasetKey": "gbif-ds-1",
                     "datasetName": "Collection de test", "license": "CC_BY_4_0"} for i in range(8)]
            page = rows[offset:offset + limit]
            return httpx.Response(200, json={"offset": offset, "limit": limit, "count": len(rows),
                                             "endOfRecords": offset + limit >= len(rows), "results": page})
        return httpx.Response(404)

    # --- NCBI E-utilities ------------------------------------------------------------------------------
    def _ncbi(self, path: str, q) -> httpx.Response:
        if path.endswith("/esearch.fcgi"):
            term = q.get("term", "")
            ids = [i for i, (_, name, _) in NCBI_RECORDS.items() if f'"{name}"' in term or
                   f'"{name.split()[0]}"[Organism]' in term]
            return httpx.Response(200, json={"esearchresult": {"count": str(len(ids)), "retmax": str(len(ids)),
                                                               "idlist": ids}})
        if path.endswith("/efetch.fcgi"):
            out = ""
            for i in q.get("id", "").split(","):
                if i in NCBI_RECORDS:
                    acc, name, seq = NCBI_RECORDS[i]
                    out += f">{acc} {name} voucher T{i} cytochrome c oxidase subunit I (COI) gene, partial cds\n"
                    out += "\n".join(seq[k:k + 70] for k in range(0, len(seq), 70)) + "\n"
            return httpx.Response(200, text=out)
        return httpx.Response(404)

    # --- BLAST ---------------------------------------------------------------------------------------
    def _blast(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            form = parse_qs(request.content.decode())
            assert form["CMD"] == ["Put"] and form["PROGRAM"] == ["blastn"]
            return httpx.Response(200, text="<!--QBlastInfoBegin\n    RID = TESTRID01\n    RTOE = 5\nQBlastInfoEnd-->")
        q = request.url.params
        if q.get("FORMAT_OBJECT") == "SearchInfo":
            self.blast_polls += 1
            st = "WAITING" if self.blast_polls == 1 else "READY"
            return httpx.Response(200, text=f"QBlastInfoBegin\n Status={st}\n ThereAreHits=yes\nQBlastInfoEnd")
        if q.get("FORMAT_TYPE") == "XML":
            return httpx.Response(200, text=BLAST_XML)
        return httpx.Response(400)

    # --- BOLD ----------------------------------------------------------------------------------------
    def _bold(self, path: str, q) -> httpx.Response:
        if path == "/api/query/preprocessor":
            term = q.get("query", "")[4:]
            if term.startswith("Testus"):
                rank = "species" if " " in term else "genus"
                return httpx.Response(200, json={"successful_terms": [{"submitted": f"na:na:{term}",
                                                                       "matched": f"tax:{rank}:{term}"}],
                                                 "failed_terms": []})
            return httpx.Response(200, json={"successful_terms": [], "failed_terms": [{"submitted": term}]})
        if path == "/api/query":
            return httpx.Response(200, json={"query_id": "Q-" + q.get("query", "").split(":")[-1].replace(" ", "_")})
        if path.startswith("/api/documents/") and path.endswith("/download"):
            name = path.split("/")[3][2:].replace("_", " ")
            fields = q.get("fields", "").split(",")
            lines = ["\t".join(fields)]
            for pid, sp, seq, coord in BOLD_RECORDS:
                if sp == name or sp.split()[0] == name:
                    row = {"processid": pid, "species": sp, "bin_uri": "BOLD:TEST" + sp[7], "marker_code": "COI-5P",
                           "nuc": seq, "coord": coord, "country/ocean": "Test", "insdc_acs": ""}
                    lines.append("\t".join(row.get(f, "") for f in fields))
            return httpx.Response(200, text="\n".join(lines) + "\n")
        return httpx.Response(404)

    # --- FathomNet -----------------------------------------------------------------------------------
    def _fathomnet(self, path: str) -> httpx.Response:
        if path.startswith("/api/boundingboxes/query/count/"):
            return httpx.Response(200, json={"concept": "Testus exemplaris", "count": 3})
        if path.startswith("/api/images/query/concept/"):
            return httpx.Response(200, json=[
                {"uuid": f"img-{i}", "url": f"https://database.fathomnet.org/static/test/{i}.png", "width": 1920,
                 "height": 1080, "depthMeters": 100.0 + i, "latitude": 36.0, "longitude": -122.0,
                 "contributorsEmail": "ne-pas-afficher@example.org",
                 "boundingBoxes": [{"concept": "Testus exemplaris", "x": 10, "y": 20, "width": 100, "height": 80}]}
                for i in range(2)])
        return httpx.Response(404)
