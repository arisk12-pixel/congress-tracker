"""Trades STOCK Act depuis l'API Tracefour (https://tracefour.com, données CC BY 4.0).

Pas de flux global : un appel par élu. La limite est de 60 requêtes/heure sans clé et 600 avec une clé
gratuite (variable d'environnement TRACEFOUR_API_KEY). On garde donc un cache par élu et on ne rafraîchit
à chaque exécution qu'une partie des élus (les plus anciennement mis à jour, plus les élus prioritaires).
"""

from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime

from tracker import DATA

from .http import get_json, read_json, write_json

log = logging.getLogger(__name__)

BASE = "https://tracefour.com/v1"
RAW = DATA / "raw"
TRADES_DIR = RAW / "trades"
MEMBERS_FILE = RAW / "members.json"
STATE_FILE = RAW / "fetch_state.json"


def _headers() -> dict[str, str]:
    key = os.environ.get("TRACEFOUR_API_KEY")
    return {"Authorization": f"Bearer {key}"} if key else {}


def has_key() -> bool:
    return bool(os.environ.get("TRACEFOUR_API_KEY"))


def min_interval() -> float:
    """Délai minimal entre deux appels pour rester sous la limite horaire."""
    return 3600 / 600 + 0.5 if has_key() else 3600 / 60 + 1


def fetch_members() -> list[dict]:
    data = get_json(f"{BASE}/congress", headers=_headers())["data"]
    write_json(MEMBERS_FILE, data)
    return data


def load_members() -> list[dict]:
    return read_json(MEMBERS_FILE, [])


MAX_TRADES = 500  # l'API ne renvoie que les 500 trades les plus récents d'un élu, sans pagination


def _trade_key(t: dict) -> str:
    return t.get("filingId") or "|".join(str(t.get(k)) for k in
                                          ("ticker", "transactionDate", "type", "amountLabel", "owner"))


def fetch_member(slug: str) -> dict:
    """Récupère les trades d'un élu et les FUSIONNE avec le cache.

    Comme l'API plafonne à 500 trades, l'historique des gros traders est tronqué : en fusionnant à chaque
    passage, le cache s'allonge au fil du temps au lieu d'être écrasé.
    """
    data = get_json(f"{BASE}/congress/{slug}", headers=_headers())["data"]
    cached = load_member(slug)
    merged = {_trade_key(t): t for t in (cached or {}).get("trades", [])}
    merged.update({_trade_key(t): t for t in data["trades"]})
    data["trades"] = sorted(merged.values(), key=lambda t: t.get("disclosureDate") or "", reverse=True)
    # Tronqué dès qu'une réponse a atteint le plafond : des trades plus anciens existent peut-être.
    data["truncated"] = len(data["trades"]) >= MAX_TRADES or bool((cached or {}).get("truncated"))
    write_json(TRADES_DIR / f"{slug}.json", data)
    return data


def load_member(slug: str) -> dict | None:
    return read_json(TRADES_DIR / f"{slug}.json")


def cached_slugs() -> list[str]:
    return sorted(p.stem for p in TRADES_DIR.glob("*.json"))


def refresh(slugs: list[str] | None = None, *, priority: list[str] | None = None,
            budget: int | None = None) -> list[str]:
    """Rafraîchit le cache.

    - `slugs` : liste explicite d'élus (mode test), sinon tous les élus connus.
    - `priority` : élus rafraîchis en premier (ceux qu'on suit).
    - `budget` : nombre maximal d'appels ; par défaut ~50 sans clé, tous avec clé.

    Renvoie la liste des élus effectivement rafraîchis.
    """
    if slugs is None:
        members = fetch_members()
        slugs = [m["slug"] for m in members]
    state: dict[str, str] = read_json(STATE_FILE, {})
    priority = [s for s in (priority or []) if s in slugs]
    others = sorted((s for s in slugs if s not in priority), key=lambda s: state.get(s, ""))
    queue = priority + others
    if budget is None:
        budget = len(queue) if has_key() else 50
    queue = queue[:budget]

    done: list[str] = []
    interval = min_interval()
    last = 0.0
    for i, slug in enumerate(queue, 1):
        wait = interval - (time.monotonic() - last)
        if last and wait > 0:
            time.sleep(wait)
        last = time.monotonic()
        try:
            fetch_member(slug)
        except Exception as exc:  # un élu en erreur ne doit pas bloquer les autres
            log.warning("Échec pour %s : %s", slug, exc)
            continue
        state[slug] = datetime.now(UTC).isoformat(timespec="seconds")
        write_json(STATE_FILE, state)
        done.append(slug)
        log.info("Trades %d/%d : %s", i, len(queue), slug)
    return done
