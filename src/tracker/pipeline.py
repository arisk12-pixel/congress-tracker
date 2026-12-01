"""Chaîne complète : récupération → calcul → export pour la page web → alertes."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from functools import cache

import yaml

from tracker import CONFIG, SITE

from . import alerts
from .metrics import REAL, Criteria, curve, evaluate, is_stock_trade, price_on_or_after, window
from .sources import committees, house_pdf, prices, sectors, tracefour
from .sources.http import read_json, write_json

log = logging.getLogger(__name__)

DATA_JSON = SITE / "data.json"
RECENT_TRADES = 25
CURVES_FOR_TOP = 40  # courbes calculées pour les élus retenus + les N meilleurs (calcul coûteux)


def _previously_selected() -> list[str]:
    data = read_json(DATA_JSON, {})
    return [m["slug"] for m in data.get("members", []) if m.get("selected")]


def run(members: list[str] | None = None, *, offline: bool = False, budget: int | None = None,
        as_of: date | None = None) -> dict:
    crit = Criteria.from_dict(yaml.safe_load((CONFIG / "criteria.yaml").read_text(encoding="utf-8")))
    committee_sectors: dict[str, list[str]] = yaml.safe_load(
        (CONFIG / "committee_sectors.yaml").read_text(encoding="utf-8"))
    as_of = as_of or date.today()

    # 1. Récupération
    if not offline:
        try:
            committees.update()
        except Exception as exc:  # non bloquant : on garde la dernière version en cache
            log.warning("Commissions non mises à jour : %s", exc)
        tracefour.refresh(members, priority=_previously_selected(), budget=budget)
    slugs = members or tracefour.cached_slugs()
    raw = {s: d for s in slugs if (d := tracefour.load_member(s))}

    # Reclassification des trades « Other » grâce aux PDF officiels de la Chambre (en mémoire seulement).
    pdf_urls = [t["sourceLink"] for d in raw.values() for t in d["trades"]
                if t.get("type") == "Other" and "ptr-pdfs" in (t.get("sourceLink") or "")]
    ptr_cache = house_pdf.update(pdf_urls) if not offline else read_json(house_pdf.CACHE, {})
    n_fixed = sum(house_pdf.reclassify(d["trades"], ptr_cache) for d in raw.values())
    log.info("%d trades « Other » reclassés depuis les PDF de la Chambre", n_fixed)

    tickers = sorted({t["ticker"].upper() for d in raw.values() for t in d["trades"] if is_stock_trade(t)})
    if not offline:
        prices.update([*tickers, crit.benchmark])
        sectors.update(tickers)

    @cache
    def series(ticker: str):
        return prices.load(ticker)

    def price(ticker: str, day: date):
        return price_on_or_after(series(ticker), day)

    sector_cache = read_json(sectors.CACHE, {})
    names, by_member, legislators = committees.load()

    # 2. Calcul par élu
    out_members = []
    trades_by_slug: dict[str, list[dict]] = {}
    for slug, d in raw.items():
        info = d["member"]
        trades = d["trades"]
        bioguide = committees.match_bioguide(info, legislators)
        codes = by_member.get(bioguide, []) if bioguide else []
        watched = {s for c in codes for s in committee_sectors.get(c, [])}

        enriched = []
        for t in trades:
            tk = (t.get("ticker") or "").upper()
            secs = sectors.sectors_for_sic((sector_cache.get(tk) or {}).get("sic"))
            enriched.append({**t, "sectors": secs, "overlap": bool(watched & set(secs))})
        trades_by_slug[slug] = enriched

        metrics = evaluate(trades, price, crit, as_of)
        year_stock = [t for t in window(enriched, as_of - timedelta(days=365), as_of) if is_stock_trade(t)]
        overlap_pct = (sum(t["overlap"] for t in year_stock) / len(year_stock)) if year_stock else None

        recent = sorted(enriched, key=lambda t: (t.get("disclosureDate") or "", t.get(REAL) or ""),
                        reverse=True)[:RECENT_TRADES]
        out_members.append({
            "slug": slug,
            "name": info.get("memberName") or slug,
            "chamber": info.get("chamber"),
            "party": info.get("party"),
            "district": info.get("district"),
            "last_disclosure": info.get("lastSeen"),
            "tracefour_url": f"https://tracefour.com/congress/{slug}",
            "committees": [{"code": c, "name": names.get(c, c)} for c in codes],
            "watched_sectors": sorted(watched),
            "overlap_pct_12m": None if overlap_pct is None else round(overlap_pct, 3),
            # Historique incomplet : les retours ne couvrent que la période depuis coverage_start.
            "truncated": len(trades) >= tracefour.MAX_TRADES or bool(d.get("truncated")),
            # Part des trades dont le type (achat/vente) reste inconnu : ils sont ignorés dans les calculs.
            "unknown_type_pct": round(sum(t.get("type") == "Other" for t in trades) / len(trades), 3)
            if trades else None,
            "coverage_start": min((t[REAL][:10] for t in trades if t.get(REAL)), default=None),
            **metrics,
            "recent_trades": [{k: t.get(k) for k in (
                "ticker", "assetDescription", "assetType", "type", "amountLabel", "owner",
                "transactionDate", "disclosureDate", "sourceLink", "sectors", "overlap")} for t in recent],
        })

    # 3. Courbes pour les élus intéressants
    ranked = sorted(out_members, key=lambda m: (m["selected"], m["global"]["excess"] or -9), reverse=True)
    for m in ranked[:max(CURVES_FOR_TOP, sum(x["selected"] for x in out_members))]:
        since = window(raw[m["slug"]]["trades"], crit.start_date, as_of)
        if m["global"]["invested"]:
            first = min(date.fromisoformat(t[REAL][:10]) for t in since if is_stock_trade(t))
            m["curve"] = curve(since, REAL, price, crit.benchmark, first, as_of)
            m["curve_delayed"] = curve(since, "disclosureDate", price, crit.benchmark, first, as_of)

    result = {
        "generated_at": datetime.now(UTC).isoformat(timespec="minutes"),
        "as_of": as_of.isoformat(),
        "criteria": {**{k: v for k, v in vars(crit).items() if k != "start_date"},
                     "start_date": crit.start_date.isoformat()},
        "members": ranked,
        "attribution": {"name": "Tracefour", "url": "https://tracefour.com", "license": "CC BY 4.0"},
    }
    write_json(DATA_JSON, result)

    # 4. Alertes pour les élus retenus
    selected = [m for m in out_members if m["selected"]]
    if not offline:
        n = alerts.notify_new(selected, trades_by_slug)
        log.info("%d alerte(s) envoyée(s)", n)
    log.info("%d élus calculés, %d retenus", len(out_members), len(selected))
    return result
