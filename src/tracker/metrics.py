"""Simulation des portefeuilles d'un élu à partir de ses trades déclarés.

Principe :
- chaque achat de X $ achète X $ du titre ET X $ de l'indice de référence (portefeuille « miroir ») ;
- chaque vente de X $ vend jusqu'à X $ de la position détenue et la même fraction du miroir lié à ce titre ;
  une vente sans achat connu (titre détenu avant les données) est ignorée ;
- retour = (valeur des positions ouvertes + produit des ventes) / total investi − 1.

La même simulation est faite à la date réelle du trade (`transactionDate`) et à sa date de publication
(`disclosureDate`) : c'est le retour « délai-ajusté », celui qu'on obtient en copiant l'élu.
Les montants sont le milieu des fourchettes déclarées : tous les résultats sont des estimations.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

PriceFn = Callable[[str, date], float | None]

REAL = "transactionDate"
DELAYED = "disclosureDate"


def trade_side(trade: dict) -> str | None:
    t = (trade.get("type") or "").lower()
    if t.startswith("purchase") or t == "buy":
        return "buy"
    if t.startswith("sale") or t == "sell":
        return "sell"
    return None  # échanges, etc.


def is_stock_trade(trade: dict) -> bool:
    return (trade.get("assetType") == "Stock" and bool(trade.get("ticker"))
            and trade_side(trade) is not None and bool(trade.get("amountMid")))


def _d(value: str | date) -> date:
    return value if isinstance(value, date) else date.fromisoformat(value[:10])


def price_on_or_after(series: pd.Series, day: date) -> float | None:
    """Clôture du jour, ou du premier jour de bourse suivant.

    Après la fin de la série (jour récent, ou titre retiré de la cote après un rachat), on prend le dernier
    cours connu. Avant le début de la série (titre pas encore coté chez le fournisseur) : None.
    """
    if series.empty:
        return None
    ts = pd.Timestamp(day)
    if ts < series.index[0] - pd.Timedelta(days=7):
        return None
    pos = series.index.searchsorted(ts)
    return float(series.iloc[min(pos, len(series) - 1)])


@dataclass
class SimResult:
    invested: float = 0.0
    value: float = 0.0          # valeur des positions ouvertes à la date d'évaluation
    proceeds: float = 0.0       # produit cumulé des ventes
    bench_value: float = 0.0
    bench_proceeds: float = 0.0
    n_trades: int = 0           # trades pris en compte
    n_skipped: int = 0          # trades sans cours disponible ou ventes sans achat connu
    positions: dict[str, float] = field(default_factory=dict)  # ticker → valeur actuelle

    @property
    def ret(self) -> float | None:
        return (self.value + self.proceeds) / self.invested - 1 if self.invested else None

    @property
    def bench_ret(self) -> float | None:
        return (self.bench_value + self.bench_proceeds) / self.invested - 1 if self.invested else None

    @property
    def excess(self) -> float | None:
        if self.ret is None or self.bench_ret is None:
            return None
        return self.ret - self.bench_ret


def simulate(trades: Iterable[dict], date_field: str, price: PriceFn, benchmark: str,
             as_of: date) -> SimResult:
    """Simule le portefeuille et son miroir, évalués à `as_of`."""
    rows = sorted((t for t in trades if is_stock_trade(t) and t.get(date_field)),
                  key=lambda t: (_d(t[date_field]), trade_side(t) == "sell"))
    shares: dict[str, float] = {}
    mirror: dict[str, float] = {}  # parts de l'indice achetées en miroir de chaque titre
    res = SimResult()
    for t in rows:
        day = _d(t[date_field])
        if day > as_of:
            continue
        ticker = t["ticker"].upper()
        p, pb = price(ticker, day), price(benchmark, day)
        if not p or not pb:
            res.n_skipped += 1
            continue
        amount = float(t["amountMid"])
        if trade_side(t) == "buy":
            shares[ticker] = shares.get(ticker, 0.0) + amount / p
            mirror[ticker] = mirror.get(ticker, 0.0) + amount / pb
            res.invested += amount
        else:
            held = shares.get(ticker, 0.0) * p
            if held <= 0:
                res.n_skipped += 1
                continue
            sold = min(amount, held)
            frac = sold / held
            shares[ticker] *= 1 - frac
            res.proceeds += sold
            res.bench_proceeds += mirror[ticker] * frac * pb
            mirror[ticker] *= 1 - frac
        res.n_trades += 1

    pb_now = price(benchmark, as_of) or 0.0
    for ticker, n in shares.items():
        value = n * (price(ticker, as_of) or 0.0)
        if value > 1:
            res.positions[ticker] = value
        res.value += value
        res.bench_value += mirror[ticker] * pb_now
    return res


def window(trades: Iterable[dict], start: date, end: date) -> list[dict]:
    """Trades dont la date RÉELLE est dans [start, end] (même ensemble pour les deux simulations)."""
    return [t for t in trades if t.get(REAL) and start <= _d(t[REAL]) <= end]


def curve(trades: list[dict], date_field: str, price: PriceFn, benchmark: str, start: date,
          end: date, step_days: int = 30) -> list[dict]:
    """Courbe de retour cumulé (portefeuille et miroir) à intervalles réguliers, pour les graphiques."""
    points = []
    day = start
    while day <= end:
        r = simulate(trades, date_field, price, benchmark, day)
        if r.invested:
            points.append({"date": day.isoformat(), "ret": round(r.ret, 4), "bench": round(r.bench_ret, 4)})
        day += timedelta(days=step_days)
    r = simulate(trades, date_field, price, benchmark, end)
    if r.invested:
        points.append({"date": end.isoformat(), "ret": round(r.ret, 4), "bench": round(r.bench_ret, 4)})
    return points


@dataclass
class Criteria:
    start_date: date
    min_excess_return: float
    min_portfolio_usd: float
    max_median_lag_days: int
    min_trades_12m: int
    min_history_days: int = 365
    benchmark: str = "SPY"

    @classmethod
    def from_dict(cls, d: dict) -> Criteria:
        return cls(start_date=_d(str(d["start_date"])), min_excess_return=float(d["min_excess_return"]),
                   min_portfolio_usd=float(d["min_portfolio_usd"]),
                   max_median_lag_days=int(d["max_median_lag_days"]),
                   min_trades_12m=int(d["min_trades_12m"]),
                   min_history_days=int(d.get("min_history_days", 365)), benchmark=d.get("benchmark", "SPY"))


def evaluate(trades: list[dict], price: PriceFn, crit: Criteria, as_of: date) -> dict:
    """Indicateurs d'un élu et verdict sur chaque critère."""
    bench = crit.benchmark
    since = window(trades, crit.start_date, as_of)
    year = window(trades, as_of - timedelta(days=365), as_of)

    g_real = simulate(since, REAL, price, bench, as_of)
    g_delay = simulate(since, DELAYED, price, bench, as_of)
    y_real = simulate(year, REAL, price, bench, as_of)
    y_delay = simulate(year, DELAYED, price, bench, as_of)
    full = simulate(trades, REAL, price, bench, as_of)

    first = min((_d(t[REAL]) for t in trades if t.get(REAL)), default=None)  # plus ancien trade connu
    gap = (abs(y_real.ret - y_delay.ret) if y_real.ret is not None and y_delay.ret is not None else None)
    lags = sorted((_d(t[DELAYED]) - _d(t[REAL])).days for t in year
                  if is_stock_trade(t) and t.get(DELAYED))
    median_lag = lags[len(lags) // 2] if lags else None
    checks = {
        "beats_index": g_real.excess is not None and g_real.excess > crit.min_excess_return,
        "portfolio": full.value >= crit.min_portfolio_usd,
        # Copiable = l'élu publie vite. None = non applicable : aucun trade d'actions sur 12 mois.
        "copyable": None if median_lag is None else median_lag <= crit.max_median_lag_days,
        "active": y_real.n_trades >= crit.min_trades_12m,
        "history": first is not None and (as_of - first).days >= crit.min_history_days,
    }

    def r(x: float | None) -> float | None:
        return None if x is None else round(x, 4)

    return {
        "global": {"ret": r(g_real.ret), "ret_delayed": r(g_delay.ret), "bench": r(g_real.bench_ret),
                   "excess": r(g_real.excess), "excess_delayed": r(g_delay.excess),
                   "invested": round(g_real.invested), "trades": g_real.n_trades},
        "year": {"ret": r(y_real.ret), "ret_delayed": r(y_delay.ret), "bench": r(y_real.bench_ret),
                 "excess": r(y_real.excess), "excess_delayed": r(y_delay.excess), "gap": r(gap),
                 "trades": y_real.n_trades,
                 "median_lag_days": median_lag},
        "portfolio_usd": round(full.value),
        "top_positions": sorted(({"ticker": k, "value": round(v)} for k, v in full.positions.items()),
                                key=lambda x: -x["value"])[:10],
        "skipped_trades": full.n_skipped,
        "checks": checks,
        "selected": all(v is True for v in checks.values()),
    }
