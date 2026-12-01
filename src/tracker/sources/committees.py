"""Commissions parlementaires (projet open data unitedstates/congress-legislators).

Rapprochement avec les élus Tracefour :
- Chambre : État + numéro de circonscription (« CA11 », « WY-AL » pour une circonscription unique) ;
- Sénat : État + nom de famille.
"""

from __future__ import annotations

import logging
import re
import unicodedata

from tracker import DATA

from .http import get_json, read_json, write_json

log = logging.getLogger(__name__)

BASE = "https://unitedstates.github.io/congress-legislators"
DIR = DATA / "raw" / "legislators"
FILES = ("legislators-current", "committees-current", "committee-membership-current")


def update() -> None:
    for name in FILES:
        write_json(DIR / f"{name}.json", get_json(f"{BASE}/{name}.json"))


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", text.lower())


def _parse_district(district: str) -> tuple[str, int | None]:
    """« CA11 » → (CA, 11) ; « WY-AL » → (WY, 0) ; « CO » → (CO, None)."""
    m = re.match(r"^([A-Z]{2})-?(AL|\d+)?$", district or "")
    if not m:
        return "", None
    state, num = m.groups()
    if num is None:
        return state, None
    return state, 0 if num == "AL" else int(num)


def load() -> tuple[dict[str, str], dict[str, list[str]], list[dict]]:
    """Renvoie (noms des commissions, commissions par bioguide, élus en exercice)."""
    legislators = read_json(DIR / "legislators-current.json", [])
    committees = read_json(DIR / "committees-current.json", [])
    membership = read_json(DIR / "committee-membership-current.json", {})
    names = {c["thomas_id"]: c["name"] for c in committees}
    by_member: dict[str, list[str]] = {}
    for code, members in membership.items():
        if code not in names:  # on ne garde que les commissions, pas les sous-commissions
            continue
        for m in members:
            by_member.setdefault(m["bioguide"], []).append(code)
    return names, by_member, legislators


def match_bioguide(member: dict, legislators: list[dict]) -> str | None:
    """Trouve l'identifiant bioguide d'un élu Tracefour (None si non trouvé, ex. élu sorti)."""
    state, district = _parse_district(member.get("district", ""))
    chamber = member.get("chamber")
    full = _norm(member.get("memberName") or member.get("name") or "")
    candidates = []
    for leg in legislators:
        term = leg["terms"][-1]
        if term["state"] != state:
            continue
        if chamber == "house" and term["type"] == "rep" and term.get("district") == district:
            candidates.append(leg)
        elif chamber == "senate" and term["type"] == "sen" and _norm(leg["name"]["last"]) in full:
            candidates.append(leg)
    if len(candidates) == 1:
        return candidates[0]["id"]["bioguide"]
    # Circonscription redécoupée ou élu remplacé : on départage par le nom de famille.
    named = [c for c in candidates if _norm(c["name"]["last"]) in full]
    return named[0]["id"]["bioguide"] if len(named) == 1 else None
