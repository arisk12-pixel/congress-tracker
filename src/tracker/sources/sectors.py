"""Secteur d'activité d'un ticker, à partir du code SIC déclaré à la SEC.

ticker → CIK (company_tickers_exchange.json) → SIC (submissions/CIK##########.json), mis en cache dans
data/sectors.json. Les grands secteurs sont définis par plages de codes SIC dans SECTORS ; un même code
peut appartenir à plusieurs secteurs (ex. assurance santé : finance et santé).
"""

from __future__ import annotations

import logging
import os
import time

from tracker import DATA

from .http import get_json, read_json, write_json

log = logging.getLogger(__name__)

CACHE = DATA / "sectors.json"
# La SEC exige un User-Agent avec un email de contact et bloque souvent les serveurs cloud sans.
# Dans GitHub Actions, le définir via le secret SEC_USER_AGENT, ex. « congress-tracker vous@exemple.com ».
SEC_HEADERS = {"User-Agent": os.environ.get("SEC_USER_AGENT") or "congress-tracker/0.1 research"}

# Secteur → plages de codes SIC (bornes incluses).
SECTORS: dict[str, list[tuple[int, int]]] = {
    "defense": [(3480, 3489), (3720, 3729), (3760, 3769), (3795, 3795), (3812, 3812)],
    "finance": [(6000, 6499), (6700, 6799)],
    "real_estate_construction": [(1500, 1799), (2400, 2499), (6500, 6599)],
    "health": [(2830, 2836), (3841, 3851), (5047, 5047), (5122, 5122), (6324, 6324), (8000, 8099)],
    "energy": [(1200, 1399), (2900, 2999), (4920, 4925)],
    "utilities": [(4900, 4991)],
    "materials_mining": [(1000, 1099), (1400, 1499), (2800, 2829), (3300, 3399)],
    "tech": [(3570, 3579), (3600, 3699), (3825, 3829), (7370, 7379)],
    "telecom_media": [(2700, 2799), (4800, 4899), (7810, 7849)],
    "transport": [(3710, 3716), (3720, 3729), (3740, 3743), (4000, 4799)],
    "agriculture_food": [(100, 999), (2000, 2199), (5140, 5159)],
    "retail_consumer": [(2300, 2399), (5200, 5999)],
    "industrial": [(3400, 3569), (3580, 3599)],
}


def sectors_for_sic(sic: int | None) -> list[str]:
    if sic is None:
        return []
    return [name for name, ranges in SECTORS.items() if any(lo <= sic <= hi for lo, hi in ranges)]


def update(tickers: list[str], *, pause: float = 0.15) -> dict[str, dict]:
    """Complète le cache pour les tickers inconnus. Renvoie {ticker: {cik, sic, name}}."""
    cache: dict[str, dict] = read_json(CACHE, {})
    missing = sorted({t.upper() for t in tickers} - set(cache))
    if not missing:
        return cache
    try:
        table = get_json("https://www.sec.gov/files/company_tickers_exchange.json", headers=SEC_HEADERS)
    except Exception as exc:  # non bloquant : on garde le cache, les secteurs manquants seront vides
        log.warning("SEC indisponible (%s) : %d tickers sans secteur pour ce passage. "
                    "Définir SEC_USER_AGENT avec un email de contact.", exc, len(missing))
        return cache
    fields = table["fields"]
    by_ticker = {row[fields.index("ticker")].upper(): row for row in table["data"]}
    for i, ticker in enumerate(missing, 1):
        row = by_ticker.get(ticker.replace(".", "-")) or by_ticker.get(ticker.replace(".", ""))
        if row is None:
            cache[ticker] = {"cik": None, "sic": None, "name": None}
            continue
        cik = row[fields.index("cik")]
        try:
            sub = get_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers=SEC_HEADERS)
            sic = int(sub["sic"]) if sub.get("sic") else None
        except Exception as exc:
            log.warning("SIC indisponible pour %s : %s", ticker, exc)
            continue  # on réessaiera à la prochaine exécution
        cache[ticker] = {"cik": cik, "sic": sic, "name": row[fields.index("name")]}
        if i % 50 == 0:
            write_json(CACHE, cache)
            log.info("Secteurs : %d/%d", i, len(missing))
        time.sleep(pause)  # la SEC limite à 10 requêtes/seconde
    write_json(CACHE, cache)
    return cache
