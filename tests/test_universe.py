from screener.universe import (
    normalize_yahoo_ticker,
    parse_nasdaq_listed,
    parse_other_listed,
    fetch_us_common_universe,
)

NASDAQ_SAMPLE = """Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
NVDA|NVIDIA Corporation - Common Stock|Q|N|N|100|N|N
QQQ|Invesco QQQ Trust, Series 1|G|N|N|100|Y|N
TEST|Test Stock|Q|Y|N|100|N|N
AACIU|Armada Acquisition Corp. III - Units|G|N|N|100|N|N
ABCDW|Example Corp - Warrant|S|N|N|100|N|N
BABA|Alibaba Group Holding Limited American Depositary Shares|Q|N|N|100|N|N
File Creation Time: 1215202618:01|||||||
"""

OTHER_SAMPLE = """ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol
BRK.B|Berkshire Hathaway Inc. New Class B Common Stock|N|BRK.B|N|100|N|BRK.B
SPY|SPDR S&P 500 ETF Trust|P|SPY|Y|100|N|SPY
BAC$L|Bank of America Preferred|N|BACpL|N|100|N|BAC-L
XYZR|Example Rights|A|XYZR|N|100|N|XYZR
PLTR|Palantir Technologies Inc. Class A Common Stock|N|PLTR|N|100|N|PLTR
File Creation Time: 1215202618:01|||||||
"""


def test_normalize_yahoo_ticker():
    assert normalize_yahoo_ticker("BRK.B") == "BRK-B"
    assert normalize_yahoo_ticker("NVDA") == "NVDA"


def test_filters_non_common_and_trailers():
    nasdaq = parse_nasdaq_listed(NASDAQ_SAMPLE)
    other = parse_other_listed(OTHER_SAMPLE)
    assert [x["ticker"] for x in nasdaq] == ["NVDA", "BABA"]
    assert nasdaq[0]["exchange"] == "NASDAQ"
    assert [x["ticker"] for x in other] == ["BRK-B", "PLTR"]
    assert other[0]["raw_symbol"] == "BRK.B"
    assert other[0]["exchange"] == "NYSE"


def test_fetch_deduplicates_across_directories():
    class FakeResp:
        def __init__(self, text):
            self.text = text

        def raise_for_status(self):
            return None

    class FakeSession:
        def get(self, url, timeout=20):
            return FakeResp(NASDAQ_SAMPLE if "nasdaqlisted" in url else OTHER_SAMPLE)

    universe = fetch_us_common_universe(session=FakeSession())
    assert [x["ticker"] for x in universe] == ["NVDA", "BABA", "BRK-B", "PLTR"]


def test_keeps_preferred_bank_and_drops_short_warrants():
    nasdaq = parse_nasdaq_listed(
        "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares\n"
        "PFBC|Preferred Bank - Common Stock|Q|N|N|100|N|N\n"
    )
    other = parse_other_listed(
        "ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol\n"
        "F.W|Ford Motor Company Wt|N|F.W|N|100|N|F.W\n"
        "ABC.WS|Example Corp Wt|N|ABC.WS|N|100|N|ABC.WS\n"
    )
    assert [x["ticker"] for x in nasdaq] == ["PFBC"]
    assert other == []

