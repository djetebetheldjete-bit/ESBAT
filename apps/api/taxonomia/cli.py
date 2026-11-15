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
    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
