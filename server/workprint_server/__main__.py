"""Tableau de bord Workprint, sans l'agent (pour la démo et le développement).

python -m workprint_server demo     charge l'audit de démonstration (demo --liste : les autres profils)
python -m workprint_server run      sert le tableau de bord sur http://127.0.0.1:8765 et affiche
                                    l'adresse d'ouverture (avec la clé locale) ; --open l'ouvre
python -m workprint_server url      dit comment ouvrir le tableau de bord

En usage normal, c'est Workprint.exe (l'agent) qui sert le tableau de bord et l'ouvre depuis son icône.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import logging

from .config import DURATIONS, data_dir, database_path, local_key
from .db import Database

PORT = 8765


def url(port: int = PORT) -> str:
    """Adresse d'ouverture du serveur de développement lancé par `run` (contient la clé locale)."""
    return f"http://127.0.0.1:{port}/ouvrir?k={local_key()}"


def running_port() -> int | None:
    """Port du tableau de bord de Workprint.exe, s'il en a écrit un dans le dossier des données."""
    try:
        port = int((data_dir() / "port.txt").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    return port if 1 <= port <= 65535 else None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="workprint_server")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run", help="servir le tableau de bord")
    p_run.add_argument("--port", type=int, default=PORT)
    p_run.add_argument("--open", action="store_true", help="ouvrir le navigateur")
    p_demo = sub.add_parser("demo", help="charger l’audit de démonstration (efface les données)")
    p_demo.add_argument("profil", nargs="?", default=None, help="profil fictif (voir --liste)")
    p_demo.add_argument("--liste", action="store_true", help="lister les profils")
    sub.add_parser("url", help="dire comment ouvrir le tableau de bord")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.cmd == "url":
        port = running_port()
        if port:
            print("Ouvre le tableau de bord depuis l’icône Workprint (ou Workprint.exe --ouvrir).")
            print(f"Il est servi sur http://127.0.0.1:{port}")
        else:
            print(
                "Workprint.exe ne tourne pas. Tableau de bord de développement : python -m workprint_server run --open"
            )
        return 0

    db = Database(database_path())
    if args.cmd == "demo":
        from .demo import DEFAULT, PROFILS, seed

        args.profil = args.profil or DEFAULT

        if args.liste or args.profil not in PROFILS:
            if not args.liste:
                print(f"Profil inconnu : {args.profil}")
            for key, p in PROFILS.items():
                print(f"  {key:<13} {p.name} : {p.story}")
            return 0 if args.liste else 1
        current = db.settings()
        if current.get("status") not in (None, "setup") and not current.get("demo"):
            print(f"Un vrai audit est enregistré dans {data_dir()} : la démo l’effacerait.")
            print('Choisis un autre dossier : $env:WORKPRINT_DATA = "$PWD\\data"')
            return 1

        with contextlib.redirect_stdout(io.StringIO()):
            profil = seed(db, profil=args.profil)
        n = len(db.query("SELECT DISTINCT date(t0, 'unixepoch', 'localtime') FROM focus"))
        duration = DURATIONS.get(db.settings().get("duration"), "quelques jours")
        name = "" if args.profil == DEFAULT else f" « {profil.name} »"
        print(
            f"Démo{name} chargée : un audit fictif de {duration}, dont {n} jour{'s' if n > 1 else ''} d’activité inventée."
        )
        print(f"Données : {data_dir()}")
        print("Pour l’ouvrir : python -m workprint_server run --open")
        return 0

    import uvicorn

    from .app import create_app

    print(f"Tableau de bord : {url(args.port)}")
    if args.open:
        import webbrowser

        webbrowser.open(url(args.port))
    uvicorn.run(create_app(db, local_key(), args.port), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
