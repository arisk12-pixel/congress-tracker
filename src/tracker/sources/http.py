"""Client HTTP commun : User-Agent, nouvelles tentatives et lecture/écriture JSON."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

import requests

log = logging.getLogger(__name__)

USER_AGENT = "congress-tracker/0.1 (+https://github.com)"

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


def get_json(url: str, *, headers: dict[str, str] | None = None, params: dict | None = None,
             retries: int = 3, timeout: int = 30) -> Any:
    """GET qui renvoie du JSON, avec nouvelles tentatives sur erreurs réseau, 429 et 5xx."""
    for attempt in range(1, retries + 1):
        try:
            resp = _session.get(url, headers=headers, params=params, timeout=timeout)
        except requests.RequestException as exc:
            if attempt == retries:
                raise
            log.warning("Erreur réseau sur %s (%s), nouvelle tentative", url, exc)
            time.sleep(2 * attempt)
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            if attempt == retries:
                resp.raise_for_status()
            wait = int(resp.headers.get("Retry-After", 5 * attempt))
            log.warning("HTTP %s sur %s, attente %ss", resp.status_code, url, wait)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("unreachable")


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
