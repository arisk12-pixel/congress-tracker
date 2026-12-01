"""Reclassification des trades « Other » à partir des déclarations PDF officielles de la Chambre.

Tracefour marque « Other » les transactions dont il n'a pas su lire le type (souvent des ventes partielles
« S (partial) » ou des déclarations amendées). Le PDF du House Clerk contient le vrai code :
P (achat), S (vente), S (partial) (vente partielle), E (échange).

Les PDF électroniques se lisent avec pypdf ; les déclarations scannées n'ont pas de texte
et restent « Other ».
Résultat mis en cache dans data/raw/house_ptr.json : {url: [lignes]} (liste vide = PDF illisible).
"""

from __future__ import annotations

import io
import logging
import re
import time

import requests
from pypdf import PdfReader

from tracker import DATA

from .http import USER_AGENT, read_json, write_json

log = logging.getLogger(__name__)

CACHE = DATA / "raw" / "house_ptr.json"
TYPES = {"P": "Purchase", "S": "Sale", "S (partial)": "Sale (Partial)", "E": "Exchange"}

# « (LHX) [ST] S 06/04/2024 06/04/2024 $1,001 - $15,000 », texte normalisé sur une ligne.
ROW = re.compile(
    r"\(([A-Za-z][A-Za-z.\-/]{0,7})\)\s*\[([A-Za-z]{2})\]\s*"
    r"(S \(partial\)|P|S|E)\s+"
    r"(\d{2}/\d{2}/\d{4})\s*(\d{2}/\d{2}/\d{4})\s*"
    r"(\$[\d,]+\s*-\s*\$[\d,]+|Over \$[\d,]+|Spouse/DC Over \$[\d,]+)"
)


def _iso(us_date: str) -> str:
    m, d, y = us_date.split("/")
    return f"{y}-{m}-{d}"


def _norm_amount(text: str) -> str:
    return re.sub(r"\s*-\s*", " - ", re.sub(r"\s+", " ", text)).strip()


def parse_text(text: str) -> list[dict]:
    flat = re.sub(r"\s+", " ", text)
    return [{"ticker": tk.upper(), "assetCode": code.upper(), "type": TYPES[typ],
             "transactionDate": _iso(d1), "amountLabel": _norm_amount(amount)}
            for tk, code, typ, d1, _d2, amount in ROW.findall(flat)]


def fetch_rows(url: str) -> list[dict]:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
    resp.raise_for_status()
    reader = PdfReader(io.BytesIO(resp.content))
    if reader.is_encrypted:
        reader.decrypt("")  # chiffrement sans mot de passe utilisateur
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return parse_text(text)


def update(urls: list[str], *, budget: int = 2000, pause: float = 0.3) -> dict[str, list[dict]]:
    """Lit les PDF pas encore en cache (au plus `budget` par exécution)."""
    cache: dict[str, list[dict]] = read_json(CACHE, {})
    todo = sorted(set(urls) - set(cache))[:budget]
    for i, url in enumerate(todo, 1):
        try:
            cache[url] = fetch_rows(url)
        except Exception as exc:  # 404, PDF corrompu… : on réessaiera au prochain passage
            log.warning("PDF illisible %s : %s", url, exc)
            continue
        if i % 100 == 0:
            write_json(CACHE, cache)
            log.info("PDF Chambre : %d/%d", i, len(todo))
        time.sleep(pause)
    write_json(CACHE, cache)
    return cache


def reclassify(trades: list[dict], cache: dict[str, list[dict]]) -> int:
    """Remplace le type « Other » par celui du PDF quand la ligne est retrouvée sans ambiguïté.

    Correspondance : même ticker et même date de transaction ; le montant départage s'il y a plusieurs
    lignes de types différents. Modifie les trades en place et renvoie le nombre de reclassifications.
    """
    def tk(s: str) -> str:  # BRK-B, BRK.B et BRK/B désignent le même titre
        return re.sub(r"[^A-Z]", "", s.upper())

    fixed = 0
    for t in trades:
        if t.get("type") != "Other" or not t.get("ticker"):
            continue
        rows = [r for r in cache.get(t.get("sourceLink") or "", [])
                if tk(r["ticker"]) == tk(t["ticker"])
                and r["transactionDate"] == (t.get("transactionDate") or "")[:10]]
        types = {r["type"] for r in rows}
        if len(types) > 1:
            amount = _norm_amount(t.get("amountLabel") or "")
            types = {r["type"] for r in rows if r["amountLabel"] == amount}
        if len(types) == 1:
            t["type"] = types.pop()
            t["typeSource"] = "house_pdf"
            fixed += 1
    return fixed
