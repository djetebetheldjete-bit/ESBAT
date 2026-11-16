"""Commandes d'administration en ligne de commande.

    python -m taxonomia.cli create-admin --email ...      # crée ou promeut un administrateur
    python -m taxonomia.cli import-taxon 127027           # fiche WoRMS (AphiaID) dans le catalogue
    python -m taxonomia.cli import-occurrences 127027 --max 1000   # occurrences OBIS d'un taxon importé
    python -m taxonomia.cli check-sources                 # interroge WoRMS et OBIS (premier test réel)
"""

import argparse
import getpass
import os
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from taxonomia.core.db import SessionLocal
from taxonomia.core.security import hash_password, password_problems
from taxonomia.modules.accounts.models import Role, User
from taxonomia.modules.runs.service import tracked_run
from taxonomia.modules.sources.http import SourceError, get_json
from taxonomia.modules.taxonomy import obis, worms
from taxonomia.modules.taxonomy.models import Taxon


def cmd_create_admin(args) -> int:
    try:  # mêmes règles de validation que l'API (sinon le compte ne pourrait pas se connecter)
        email = TypeAdapter(EmailStr).validate_python(args.email).lower()
    except ValidationError as exc:
        print(f"Adresse e-mail refusée : {exc.errors()[0]['msg']}", file=sys.stderr)
        return 1
    password = os.environ.get("TAXONOMIA_ADMIN_PASSWORD") or getpass.getpass("Mot de passe : ")
    problems = password_problems(password, email)
    if problems:
        print("Mot de passe refusé : " + " ; ".join(problems), file=sys.stderr)
        return 1
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, full_name=args.name, organization=args.organization)
            db.add(user)
        user.password_hash = hash_password(password)
        user.role = Role.ADMIN.value
        user.is_active = True
        db.commit()
        print(f"Administrateur prêt : {user.email}")
    return 0


def cmd_import_taxon(args) -> int:
    with SessionLocal() as db:
        try:
            with tracked_run(db, kind="worms.import", title=f"Import WoRMS : AphiaID {args.aphia_id}",
                             params={"aphia_id": args.aphia_id}, trigger="cli") as rec:
                out = worms.run_import(db, rec)
        except SourceError as exc:
            print(f"Échec : {exc}", file=sys.stderr)
            return 1
        t = db.get(Taxon, out["taxon_id"])
        print(f"{t.scientific_name} {t.authority or ''} — {t.rank}, statut WoRMS « {t.status} » "
              f"({len(t.synonyms)} synonyme(s)). Exécution {rec.run.id}.")
    return 0


def cmd_import_occurrences(args) -> int:
    with SessionLocal() as db:
        t = db.scalar(select(Taxon).where(Taxon.aphia_id == args.aphia_id))
        if t is None:
            print("Taxon absent du catalogue : lancez d'abord import-taxon.", file=sys.stderr)
            return 1
        try:
            with tracked_run(db, kind="obis.occurrences", title=f"Occurrences OBIS : {t.scientific_name}",
                             params={"taxon_id": str(t.id), "aphia_id": t.aphia_id, "max_records": args.max},
                             trigger="cli") as rec:
                res = obis.run_import(db, rec)
        except SourceError as exc:
            print(f"Échec : {exc}", file=sys.stderr)
            return 1
    print(f"OBIS annonce {res['total_at_source']} occurrence(s) ; {res['received']} reçue(s), "
          f"{res['created']} créée(s), {res['skipped']} ignorée(s).")
    return 0


def cmd_check_sources(args) -> int:
    """Premier test réel : une requête simple à chaque source connectée, sans rien enregistrer au catalogue."""
    from taxonomia.core.config import get_settings

    s = get_settings()
    checks = [("worms", f"{s.worms_api.rstrip('/')}/AphiaRecordByAphiaID/{args.aphia_id}", None),
              ("obis", f"{s.obis_api.rstrip('/')}/occurrence", {"taxonid": args.aphia_id, "size": 1})]
    code = 0
    with SessionLocal() as db:
        for key, url, params in checks:
            try:
                body, meta = get_json(db, key, url, params, use_cache=False)
                print(f"[OK] {key.upper()} : {meta.url} (sha256 {meta.sha256[:16]}…)")
            except SourceError as exc:
                print(f"[ÉCHEC] {key.upper()} : {exc}")
                code = 1
        db.commit()
    return code


def cmd_verify_sources(args) -> int:
    """Test réel complet des six sources par les connecteurs de la plateforme (petits volumes).

    Importe réellement dans la base courante : à lancer sur une base de vérification ou en production en
    connaissance de cause (les données importées sont de vraies données, avec leur provenance).
    """
    from taxonomia.modules.genetics import references
    from taxonomia.modules.taxonomy import fathomnet, gbif

    ok = True

    def step(label, fn):
        nonlocal ok
        try:
            print(f"[OK] {label} : {fn()}")
        except Exception as exc:  # noqa: BLE001 — chaque source est testée indépendamment
            ok = False
            print(f"[ÉCHEC] {label} : {type(exc).__name__} : {exc}")

    with SessionLocal() as db:
        holder: dict = {}

        def _worms():
            with tracked_run(db, kind="worms.import", title=f"Vérification WoRMS {args.aphia_id}",
                             params={"aphia_id": args.aphia_id}, trigger="cli") as rec:
                t = worms.import_taxon(db, rec, args.aphia_id)
            holder["taxon"] = t
            return (f"{t.scientific_name} {t.authority or ''}, {t.rank}, {len(t.classification)} rangs, "
                    f"{len(t.synonyms)} synonyme(s)")

        def _obis():
            t = holder["taxon"]
            with tracked_run(db, kind="obis.occurrences", title="Vérification OBIS", trigger="cli",
                             params={"taxon_id": str(t.id), "max_records": args.max}) as rec:
                r = obis.run_import(db, rec)
            return f"{r['total_at_source']} annoncées, {r['received']} reçues, {r['created']} créées"

        def _gbif():
            t = holder["taxon"]
            m = gbif.match(db, t)
            with tracked_run(db, kind="gbif.occurrences", title="Vérification GBIF", trigger="cli",
                             params={"taxon_id": str(t.id), "max_records": args.max}) as rec:
                r = gbif.run_import(db, rec)
            return (f"correspondance {m['match_type']} (clé {m['usage_key']}), "
                    f"{r.get('received')} occurrence(s) reçue(s)")

        def _sequences(src):
            def run():
                t = holder["taxon"]
                with tracked_run(db, kind="genetics.references", title=f"Vérification {src.upper()}", trigger="cli",
                                 params={"name": t.scientific_name, "sources": [src]}) as rec:
                    r = references.run_import(db, rec)
                return f"{r[src].get('received')} séquence(s) COI reçue(s)"
            return run

        def _fathomnet():
            r = fathomnet.reference_images(db, args.concept)
            return f"concept « {args.concept} » : {r['annotations']} annotation(s), {len(r['images'])} image(s)"

        step("WoRMS", _worms)
        if "taxon" in holder:
            step("OBIS", _obis)
            step("GBIF", _gbif)
            step("NCBI GenBank", _sequences("ncbi"))
            step("BOLD Systems", _sequences("bold"))
        else:
            ok = False
            print("[NON TESTÉ] OBIS, GBIF, NCBI, BOLD : le taxon WoRMS n'a pas pu être importé")
        step("FathomNet", _fathomnet)
        db.commit()
    return 0 if ok else 1


def main() -> int:
    p = argparse.ArgumentParser(prog="taxonomia", description="Administration de TAXONOMIA AI")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("create-admin", help="crée ou promeut un administrateur")
    s.add_argument("--email", required=True)
    s.add_argument("--name", default="Administrateur")
    s.add_argument("--organization", default=None)
    s.set_defaults(func=cmd_create_admin)
    s = sub.add_parser("import-taxon", help="importe une fiche WoRMS (AphiaID) dans le catalogue")
    s.add_argument("aphia_id", type=int)
    s.set_defaults(func=cmd_import_taxon)
    s = sub.add_parser("import-occurrences", help="importe des occurrences OBIS pour un taxon du catalogue")
    s.add_argument("aphia_id", type=int)
    s.add_argument("--max", type=int, default=1000)
    s.set_defaults(func=cmd_import_occurrences)
    s = sub.add_parser("check-sources", help="vérifie que WoRMS et OBIS répondent depuis ce serveur")
    s.add_argument("--aphia-id", type=int, default=127027, help="AphiaID de test (127027 = Thunnus albacares)")
    s.set_defaults(func=cmd_check_sources)
    s = sub.add_parser("verify-sources",
                       help="test réel des six sources par les connecteurs (importe un peu de données)")
    s.add_argument("--aphia-id", type=int, default=127027, help="AphiaID de test (127027 = Thunnus albacares)")
    s.add_argument("--max", type=int, default=20, help="occurrences importées au plus par source")
    s.add_argument("--concept", default="Sebastolobus", help="concept FathomNet de test")
    s.set_defaults(func=cmd_verify_sources)
    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
