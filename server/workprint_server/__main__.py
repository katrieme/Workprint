"""CLI du serveur Workprint.

python -m workprint_server init [--org "Nom PME"] [--password ...]
python -m workprint_server run
python -m workprint_server set-password
python -m workprint_server demo [--agents 12 --days 10]
"""

from __future__ import annotations

import argparse
import getpass
import logging
import sys

from .config import ServerConfig, data_dir, hash_password


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="workprint_server")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="créer la configuration (jeton, mot de passe admin)")
    p_init.add_argument("--org", default=None)
    p_init.add_argument("--password", default=None)
    p_init.add_argument("--port", type=int, default=8765)
    p_init.add_argument("--host", default="0.0.0.0")
    p_init.add_argument("--clicks", action="store_true", help="activer la capture des clics")
    sub.add_parser("run", help="démarrer le serveur")
    sub.add_parser("set-password", help="changer le mot de passe administrateur")
    p_demo = sub.add_parser("demo", help="charger des données de démonstration")
    p_demo.add_argument("--agents", type=int, default=12)
    p_demo.add_argument("--days", type=int, default=10)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.cmd == "init":
        try:
            cfg, secrets_ = ServerConfig.initialize(admin_password=args.password, org_name=args.org)
        except FileExistsError as exc:
            print(f"Configuration déjà présente : {exc}")
            return 1
        cfg.data["port"], cfg.data["host"] = args.port, args.host
        cfg.policy["collect_clicks"] = args.clicks
        cfg.save()
        print(f"Configuration créée dans {data_dir() / 'server.json'}")
        print(f"  Utilisateur admin : {secrets_['admin_user']}")
        if not args.password:
            print(f"  Mot de passe admin : {secrets_['admin_password']}   (à noter, il n'est pas stocké en clair)")
        print(f"  Jeton d'enrôlement des agents : {secrets_['enroll_token']}")
        return 0

    cfg = ServerConfig()
    if args.cmd == "set-password":
        pw = getpass.getpass("Nouveau mot de passe : ")
        if len(pw) < 10 or pw != getpass.getpass("Confirmer : "):
            print("Mot de passe trop court (10 caractères min.) ou différent.")
            return 1
        cfg.data["admin_password_hash"] = hash_password(pw)
        cfg.save()
        print("Mot de passe mis à jour.")
        return 0

    if args.cmd == "demo":
        from .demo import seed

        seed(cfg, agents=args.agents, days=args.days)
        return 0

    import uvicorn

    from .app import create_app

    ssl = {}
    if cfg.get("ssl_certfile") and cfg.get("ssl_keyfile"):
        ssl = {"ssl_certfile": cfg["ssl_certfile"], "ssl_keyfile": cfg["ssl_keyfile"]}
    uvicorn.run(
        create_app(cfg),
        host=cfg.get("host", "0.0.0.0"),
        port=int(cfg.get("port", 8765)),
        proxy_headers=True,
        log_level="info",
        **ssl,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
