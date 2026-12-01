"""Cours de clôture ajustés (dividendes et divisions inclus).

Fournisseur actuel : l'API « chart » de Yahoo Finance, non officielle. Tout passe par `fetch_history`
pour pouvoir changer de fournisseur sans toucher au reste.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from tracker import DATA

from .http import get_json

log = logging.getLogger(__name__)

PRICES_DIR = DATA / "prices"
START = date(2018, 1, 1)
CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"


def _yahoo_symbol(ticker: str) -> str:
    # Yahoo écrit BRK-B là où les déclarations écrivent BRK.B ou BRK/B.
    return ticker.replace(".", "-").replace("/", "-")


def fetch_history(ticker: str, start: date) -> pd.Series:
    """Série date → clôture ajustée depuis `start` (vide si le ticker est inconnu)."""
    p1 = int(datetime.combine(start, datetime.min.time(), UTC).timestamp())
    p2 = int(datetime.now(UTC).timestamp())
    try:
        data = get_json(CHART_URL.format(symbol=_yahoo_symbol(ticker)),
                        params={"period1": p1, "period2": p2, "interval": "1d"},
                        headers={"User-Agent": "Mozilla/5.0"})
    except Exception as exc:
        log.warning("Cours indisponibles pour %s : %s", ticker, exc)
        return pd.Series(dtype=float)
    result = (data.get("chart") or {}).get("result")
    if not result or not result[0].get("timestamp"):
        return pd.Series(dtype=float)
    r = result[0]
    adj = r["indicators"].get("adjclose") or r["indicators"]["quote"]
    values = adj[0].get("adjclose") or adj[0].get("close")
    idx = pd.to_datetime(r["timestamp"], unit="s").normalize()
    s = pd.Series(values, index=idx, dtype=float).dropna()
    return s[~s.index.duplicated(keep="last")]


def _path(ticker: str):
    return PRICES_DIR / f"{_yahoo_symbol(ticker)}.csv"


def load(ticker: str) -> pd.Series:
    path = _path(ticker)
    if not path.exists():
        return pd.Series(dtype=float)
    df = pd.read_csv(path, parse_dates=["date"])
    return pd.Series(df["close"].values, index=df["date"], dtype=float)


def update(tickers: list[str], *, pause: float = 0.3, max_age_days: int = 0) -> None:
    """Met à jour le cache CSV de chaque ticker de façon incrémentale.

    Les cours ajustés changent rétroactivement à chaque dividende : on retélécharge l'historique complet
    une fois par semaine (le lundi), sinon seulement les derniers jours.
    """
    PRICES_DIR.mkdir(parents=True, exist_ok=True)
    full_refresh = date.today().weekday() == 0
    for i, ticker in enumerate(sorted(set(tickers)), 1):
        cached = load(ticker)
        if cached.empty and _path(ticker).exists() and not full_refresh:
            continue  # ticker inconnu du fournisseur : on ne réessaie que le lundi
        if not cached.empty and (date.today() - cached.index[-1].date()).days <= max_age_days:
            continue
        if cached.empty or full_refresh:
            series = fetch_history(ticker, START)
        else:
            recent = fetch_history(ticker, cached.index[-1].date() - timedelta(days=7))
            series = pd.concat([cached[cached.index < recent.index.min()] if not recent.empty else cached,
                                recent])
        if series.empty:
            if cached.empty:
                # On mémorise l'échec pour ne pas réessayer à chaque exécution.
                _path(ticker).write_text("date,close\n", encoding="utf-8")
            continue
        pd.DataFrame({"date": series.index.strftime("%Y-%m-%d"), "close": series.round(4).values}).to_csv(
            _path(ticker), index=False)
        if i % 25 == 0:
            log.info("Cours : %d tickers traités", i)
        time.sleep(pause)
