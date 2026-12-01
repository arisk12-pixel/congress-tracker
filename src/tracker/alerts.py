"""Alertes push via ntfy.sh (application gratuite iOS/Android).

Le sujet ntfy est lu dans la variable d'environnement NTFY_TOPIC (secret GitHub) : quiconque le connaît peut
lire les alertes, il doit donc être long et aléatoire.
Sans NTFY_TOPIC, les alertes sont seulement journalisées.
Au premier lancement, tous les trades existants sont marqués comme vus pour ne pas envoyer d'avalanche.
"""

from __future__ import annotations

import logging
import os
from datetime import date, timedelta

import requests

from tracker import DATA

from .sources.http import read_json, write_json

log = logging.getLogger(__name__)

STATE = DATA / "alerts_state.json"


def _trade_id(t: dict) -> str:
    return t.get("filingId") or "|".join(str(t.get(k)) for k in
                                          ("memberSlug", "ticker", "transactionDate", "type", "amountLabel"))


def _message(member: dict, t: dict) -> tuple[str, str, str]:
    side = "ACHAT" if (t.get("type") or "").lower().startswith("purchase") else "VENTE"
    title = f"{side} {t.get('ticker') or '?'} — {member['name']}"
    overlap = " · ⚠️ chevauchement commission" if t.get("overlap") else ""
    body = (f"{t.get('amountLabel', '')} · {t.get('assetType', '')} ({t.get('owner', '')})\n"
            f"Trade le {t.get('transactionDate')} · publié le {t.get('disclosureDate')}{overlap}")
    return title, body, t.get("sourceLink") or ""


def send(title: str, body: str, link: str = "") -> bool:
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        log.info("[alerte non envoyée, NTFY_TOPIC absent] %s — %s", title, body)
        return False
    headers = {"Title": title.encode("utf-8"), "Tags": "chart_with_upwards_trend"}
    if link:
        headers["Click"] = link
    resp = requests.post(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"), headers=headers, timeout=20)
    resp.raise_for_status()
    return True


MAX_AGE_DAYS = 7  # au-delà, une déclaration n'est plus une « nouvelle »


def notify_new(members: list[dict], trades_by_slug: dict[str, list[dict]],
               today: date | None = None) -> int:
    """Envoie une alerte par nouveau trade des élus suivis. Renvoie le nombre d'alertes envoyées.

    N'alerte que pour les déclarations publiées depuis moins de MAX_AGE_DAYS jours : un élu qui devient
    « retenu » ne déclenche pas une alerte pour chacun de ses anciens trades.
    """
    state = read_json(STATE)
    first_run = state is None
    seen: set[str] = set(state or [])
    cutoff = ((today or date.today()) - timedelta(days=MAX_AGE_DAYS)).isoformat()
    sent = 0
    for member in members:
        for t in trades_by_slug.get(member["slug"], []):
            tid = _trade_id(t)
            if tid in seen:
                continue
            seen.add(tid)
            if first_run or (t.get("disclosureDate") or "") < cutoff:
                continue
            try:
                sent += send(*_message(member, t))
            except requests.RequestException as exc:
                log.warning("Alerte non envoyée (%s) : %s", tid, exc)
                seen.discard(tid)  # on réessaiera au prochain passage
    write_json(STATE, sorted(seen))
    return sent
