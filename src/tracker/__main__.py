"""Point d'entrée : `python -m tracker run [--members a,b] [--offline] [--budget N]`."""

from __future__ import annotations

import argparse
import logging
import sys

from .pipeline import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracker")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run", help="récupère les données, calcule et écrit site/data.json")
    p_run.add_argument("--members", help="slugs Tracefour séparés par des virgules (test)")
    p_run.add_argument("--offline", action="store_true", help="n'utilise que les caches locaux")
    p_run.add_argument("--budget", type=int, help="nombre maximal d'appels Tracefour")
    sub.add_parser("test-alert", help="envoie une notification de test sur NTFY_TOPIC")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.cmd == "run":
        members = [s.strip() for s in args.members.split(",")] if args.members else None
        run(members, offline=args.offline, budget=args.budget)
    elif args.cmd == "test-alert":
        from .alerts import send
        ok = send("Congress Tracker", "Notification de test : les alertes fonctionnent.")
        print("Envoyée" if ok else "NTFY_TOPIC absent : rien envoyé")
    return 0


if __name__ == "__main__":
    sys.exit(main())
