import numpy as np
import pandas as pd
from screener.market import (
    count_distribution_days,
    detect_follow_through_day,
    analyze_market_direction,
)


def _make_index_df(closes, volumes):
    dates = pd.bdate_range("2025-11-01", periods=len(closes))
    c = np.array(closes, dtype=float)
    return pd.DataFrame(
        {"Open": c, "High": c * 1.005, "Low": c * 0.995, "Close": c, "Volume": np.array(volumes, dtype=float)},
        index=dates,
    )


def test_distribution_days_and_5pct_rally_expiry():
    closes = [100.0] * 240
    vols = [1000.0] * 240
    # Inject 2 distribution days, then rally +6% from the first one so only 1 stays active
    closes[220] = 99.5
    vols[220] = 1500.0
    for i in range(221, 236):
        closes[i] = 105.0
        vols[i] = 900.0
    closes[237] = 104.0
    vols[237] = 1600.0  # -0.95% on higher volume -> active
    df = _make_index_df(closes, vols)
    res = count_distribution_days(df)
    assert res["count"] == 1


def test_follow_through_day_day4_plus():
    closes = [100.0] * 220 + [90.0, 91.0, 91.2, 91.3, 93.0]
    vols = [1000.0] * 220 + [1200.0, 1000.0, 950.0, 900.0, 1400.0]
    df = _make_index_df(closes, vols)
    ftd = detect_follow_through_day(df)
    assert ftd["has_ftd"] is True
    assert ftd["rally_day"] >= 4


def test_market_split_flag_between_oneil_and_minervini():
    # Build uptrending indices with 5 recent distribution days -> O'Neil Under Pressure / Correction, Minervini Risk-On
    closes = list(np.linspace(80.0, 120.0, 250))
    vols = [1000.0] * 250
    for idx in [235, 238, 241, 244, 247]:
        closes[idx] = closes[idx - 1] * 0.994
        vols[idx] = 2000.0
    df = _make_index_df(closes, vols)
    breadth = {"pct_stage2": 18.5, "net_new_highs": 42, "liquid_count": 1500, "stage2_count": 278}
    m = analyze_market_direction(df, df.copy(), breadth)
    assert m["oneil_status"] in ("Uptrend Under Pressure", "Market in Correction")
    assert m["minervini_status"] == "Risk-On"
    assert m["is_split"] is True
    assert m["split_reason"]


def test_ftd_invalidated_when_subsequent_close_breaks_below():
    closes = [100.0] * 220 + [90.0, 91.0, 91.2, 91.3, 93.0, 91.5]
    vols = [1000.0] * 220 + [1200.0, 1000.0, 950.0, 900.0, 1400.0, 1500.0]
    df = _make_index_df(closes, vols)
    ftd = detect_follow_through_day(df)
    assert ftd["has_ftd"] is False


def test_missing_benchmark_indices_marked_unverified():
    m = analyze_market_direction(pd.DataFrame(), pd.DataFrame(), {"pct_stage2": 0.0, "net_new_highs": 0})
    assert m["oneil_status"] == "[UNVERIFIED]"
    assert m["minervini_status"] == "[UNVERIFIED]"
    assert m["is_split"] is False

