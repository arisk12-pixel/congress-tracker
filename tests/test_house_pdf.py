from tracker.sources.house_pdf import parse_text, reclassify

# Extraits réels (texte extrait par pypdf) : ancien et nouveau format de la Chambre.
OLD = """uS Foods Holding Corp. (uSFD)
[ST]
P
06/04/2020 06/04/2020 $1,001 - $15,000 g
fedcF
IlINg  S TATuS : New uS Foods Holding Corp. (uSFD)
[ST]
S (partial)
06/23/2020 06/23/2020 $1,001 - $15,000 g"""

NEW = """2000120643 SP L3Harris Technologies, Inc.
Common Stock (LHX) [ST]
S 06/04/2024 06/04/2024 $1,001 - $15,000
SP Berkshire Hathaway Inc. New (BRK.B) [ST] S (partial) 04/04/2024 04/05/2024 $1,000,001 -
$5,000,000"""


def test_parse_old_and_new_formats():
    rows = parse_text(OLD) + parse_text(NEW)
    assert [(r["ticker"], r["type"], r["transactionDate"]) for r in rows] == [
        ("USFD", "Purchase", "2020-06-04"),
        ("USFD", "Sale (Partial)", "2020-06-23"),
        ("LHX", "Sale", "2024-06-04"),
        ("BRK.B", "Sale (Partial)", "2024-04-04"),
    ]
    assert rows[-1]["amountLabel"] == "$1,000,001 - $5,000,000"


def test_reclassify_matches_ticker_date_and_amount():
    url = "https://example/ptr.pdf"
    cache = {url: parse_text(OLD) + parse_text(NEW)}
    trades = [
        {"type": "Other", "ticker": "USFD", "transactionDate": "2020-06-23", "sourceLink": url},
        {"type": "Other", "ticker": "BRK-B", "transactionDate": "2024-04-04", "sourceLink": url},
        {"type": "Other", "ticker": "ZZZ", "transactionDate": "2024-04-04", "sourceLink": url},
        {"type": "Purchase", "ticker": "LHX", "transactionDate": "2024-06-04", "sourceLink": url},
    ]
    assert reclassify(trades, cache) == 2
    assert [t["type"] for t in trades] == ["Sale (Partial)", "Sale (Partial)", "Other", "Purchase"]
