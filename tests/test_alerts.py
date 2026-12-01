from datetime import date

from tracker import alerts


def _trade(fid, disclosed):
    return {"filingId": fid, "ticker": "AAA", "type": "Purchase", "disclosureDate": disclosed,
            "transactionDate": "2026-01-01"}


def test_only_recent_unseen_trades_alert(tmp_path, monkeypatch):
    monkeypatch.setattr(alerts, "STATE", tmp_path / "state.json")
    sent = []
    monkeypatch.setattr(alerts, "send", lambda *a: sent.append(a[0]) or True)
    member = [{"slug": "x", "name": "X"}]
    today = date(2026, 12, 1)

    # Premier passage : tout est marqué comme vu, rien n'est envoyé.
    assert alerts.notify_new(member, {"x": [_trade("a", "2026-11-30")]}, today) == 0

    trades = [_trade("a", "2026-11-30"),   # déjà vu
              _trade("b", "2026-11-29"),   # nouveau et récent → alerte
              _trade("c", "2025-04-04")]   # nouveau mais ancien (élu nouvellement retenu) → pas d'alerte
    assert alerts.notify_new(member, {"x": trades}, today) == 1
    assert len(sent) == 1

    # Rien de nouveau au passage suivant.
    assert alerts.notify_new(member, {"x": trades}, today) == 0
