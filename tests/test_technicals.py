import numpy as np
import pandas as pd
from screener.technicals import (
    compute_stock_technicals,
    assign_rs_percentiles,
    evaluate_trend_template,
)


def _make_uptrend_df(days=280, start=50.0, end=120.0, volume=1_000_000):
    dates = pd.bdate_range("2025-11-01", periods=days)
    close = np.linspace(start, end, days)
    return pd.DataFrame(
        {
            "Open": close * 0.995,
            "High": close * 1.01,
            "Low": close * 0.99,
            "Close": close,
            "Volume": np.full(days, volume, dtype=float),
        },
        index=dates,
    )


def test_liquidity_and_history_gates():
    short_df = _make_uptrend_df(days=180)
    assert compute_stock_technicals("SHORT", short_df) is None

    cheap_df = _make_uptrend_df(days=260, start=5.0, end=9.5, volume=5_000_000)
    assert compute_stock_technicals("CHEAP", cheap_df) is None

    illiquid_df = _make_uptrend_df(days=260, start=20.0, end=40.0, volume=100_000)
    assert compute_stock_technicals("THIN", illiquid_df) is None


def test_rs_formula_and_percentile_ranking():
    recs = []
    for t, s, e in [("LAG", 100.0, 90.0), ("MID", 80.0, 110.0), ("LEAD", 40.0, 140.0)]:
        r = compute_stock_technicals(t, _make_uptrend_df(280, s, e, 2_000_000))
        assert r is not None
        recs.append(r)
    ranked = {r["ticker"]: r for r in assign_rs_percentiles(recs)}
    assert ranked["LEAD"]["rs_est"] == 99
    assert ranked["LAG"]["rs_est"] == 1
    assert ranked["MID"]["rs_est"] > ranked["LAG"]["rs_est"]


import math


def test_trend_template_8_rules_and_near_miss():
    rec = compute_stock_technicals("LEAD", _make_uptrend_df(280, 40.0, 140.0, 2_000_000))
    rec["rs_est"] = 92
    tt = evaluate_trend_template(rec)
    assert tt["passed_all"] is True
    assert tt["passed_count"] == 8
    assert tt["meets_2013_low_30pct"] is True

    near = dict(rec, rs_est=76)
    tt_near = evaluate_trend_template(near)
    assert tt_near["passed_all"] is False
    assert tt_near["passed_count"] == 7
    assert len(tt_near["failed_rules"]) == 1
    assert "RS" in tt_near["failed_rules"][0]


def test_nan_high_low_sanitized_to_finite_floats():
    df = _make_uptrend_df(290, 40.0, 140.0, 2_000_000)
    df.iloc[-15:, df.columns.get_loc("High")] = np.nan
    df.iloc[-15:, df.columns.get_loc("Low")] = np.nan
    rec = compute_stock_technicals("NANHL", df)
    assert rec is not None
    for k, v in rec.items():
        if isinstance(v, float):
            assert math.isfinite(v), f"{k} was non-finite: {v}"

