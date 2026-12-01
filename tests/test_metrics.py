from datetime import date

import pandas as pd
import pytest

from tracker.metrics import (
    DELAYED,
    REAL,
    Criteria,
    evaluate,
    price_on_or_after,
    simulate,
)

# Jours de bourse fictifs : 2 (ven.), 5 (lun.), 6, 7 janvier 2026, puis 2 février.
DAYS = pd.to_datetime(["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-02-02"])
SERIES = {
    "AAA": pd.Series([10.0, 10.0, 12.0, 15.0, 20.0], index=DAYS),
    "SPY": pd.Series([100.0, 100.0, 100.0, 110.0, 110.0], index=DAYS),
}


def price(ticker, day):
    return price_on_or_after(SERIES.get(ticker, pd.Series(dtype=float)), day)


def trade(side, real, disclosed, amount=1000.0, ticker="AAA", asset="Stock"):
    return {"type": side, "ticker": ticker, "assetType": asset, "amountMid": amount,
            REAL: real, DELAYED: disclosed}


AS_OF = date(2026, 2, 2)


def test_price_weekend_uses_next_trading_day():
    assert price("AAA", date(2026, 1, 3)) == 10.0  # samedi → lundi 5
    assert price("AAA", date(2026, 3, 1)) == 20.0  # après la série → dernier cours
    assert price("AAA", date(2025, 6, 1)) is None  # avant la série


def test_buy_only():
    r = simulate([trade("Purchase", "2026-01-05", "2026-01-07")], REAL, price, "SPY", AS_OF)
    assert r.invested == 1000
    assert r.ret == pytest.approx(1.0)       # 10 → 20
    assert r.bench_ret == pytest.approx(0.1)  # 100 → 110
    assert r.excess == pytest.approx(0.9)


def test_delay_adjusted_uses_disclosure_date():
    r = simulate([trade("Purchase", "2026-01-05", "2026-01-07")], DELAYED, price, "SPY", AS_OF)
    assert r.ret == pytest.approx(20 / 15 - 1)
    assert r.bench_ret == pytest.approx(0.0)  # SPY acheté à 110, vaut 110


def test_buy_then_partial_sale():
    trades = [trade("Purchase", "2026-01-05", "2026-01-05"),           # 100 parts à 10
              trade("Sale (Partial)", "2026-01-06", "2026-01-06", 600)]  # 50 parts à 12
    r = simulate(trades, REAL, price, "SPY", AS_OF)
    assert r.proceeds == pytest.approx(600)
    assert r.value == pytest.approx(50 * 20)
    assert r.ret == pytest.approx((1000 + 600) / 1000 - 1)
    # Miroir : 10 parts SPY, moitié vendue à 100, moitié valant 110.
    assert r.bench_ret == pytest.approx((500 + 550) / 1000 - 1)


def test_sale_capped_at_position_value():
    trades = [trade("Purchase", "2026-01-05", "2026-01-05"),
              trade("Sale", "2026-01-06", "2026-01-06", 5000)]  # vend tout : 1200 $
    r = simulate(trades, REAL, price, "SPY", AS_OF)
    assert r.proceeds == pytest.approx(1200)
    assert r.value == pytest.approx(0)


def test_sale_without_known_buy_is_ignored():
    r = simulate([trade("Sale", "2026-01-06", "2026-01-06")], REAL, price, "SPY", AS_OF)
    assert r.invested == 0 and r.ret is None and r.n_skipped == 1


def test_options_and_unknown_prices_are_excluded():
    trades = [trade("Purchase", "2026-01-05", "2026-01-05", asset="Stock Option"),
              trade("Purchase", "2026-01-05", "2026-01-05", ticker="ZZZ")]
    r = simulate(trades, REAL, price, "SPY", AS_OF)
    assert r.invested == 0 and r.n_skipped == 1  # l'option n'est même pas comptée


def test_evaluate_checks():
    crit = Criteria(start_date=date(2020, 1, 1), min_excess_return=0.0, min_portfolio_usd=1000,
                    max_delay_gap=0.7, min_trades_12m=1)  # écart réel : 1.0 − 0.333 = 0.667
    out = evaluate([trade("Purchase", "2026-01-05", "2026-01-07")], price, crit, AS_OF)
    # Un seul mois d'historique : tout est vert sauf l'historique minimal (365 jours par défaut).
    assert out["checks"] == {"beats_index": True, "portfolio": True, "copyable": True, "active": True,
                             "history": False}
    assert out["selected"] is False
    crit.min_history_days = 20
    assert evaluate([trade("Purchase", "2026-01-05", "2026-01-07")], price, crit, AS_OF)["selected"] is True
    assert out["year"]["gap"] == pytest.approx(1.0 - (20 / 15 - 1), abs=1e-4)
    assert out["year"]["median_lag_days"] == 2

    strict = Criteria(start_date=date(2020, 1, 1), min_excess_return=0.0, min_portfolio_usd=1000,
                      max_delay_gap=0.05, min_trades_12m=1)
    assert evaluate([trade("Purchase", "2026-01-05", "2026-01-07")], price, strict, AS_OF)[
        "checks"]["copyable"] is False
