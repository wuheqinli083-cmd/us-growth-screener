from screener.scoring import (
    score_minervini_sepa,
    score_oneil_canslim,
    classify_stock_recommendation,
)


def _base_tech(rs=94, atr_r=0.65, vol_dry=0.70, up_down=1.6, pct_high=4.0, sma200_4m=True):
    return {
        "ticker": "TEST",
        "close": 120.0,
        "rs_est": rs,
        "pct_from_52w_high": pct_high,
        "pct_above_52w_low": 95.0,
        "sma200_4m_up": sma200_4m,
        "up_down_vol_ratio_50d": up_down,
        "atr_contraction_ratio": atr_r,
        "vol_dryup_ratio": vol_dry,
    }


def _tt_pass():
    return {"passed_count": 8, "passed_all": True, "meets_2013_low_30pct": True, "within_15pct_high": True}


def test_code33_turnaround_is_minervini_pick_and_split():
    tech = _base_tech(rs=95)
    fund = {
        "code_33": True,
        "eps_accelerating_3q": True,
        "sales_accelerating_3q": True,
        "margin_expanding_3q": True,
        "latest_q_eps_yoy": 85.0,
        "latest_q_sales_yoy": 42.0,
        "annual_eps_3yr_cagr": None,
        "annual_eps_consistent_3yr": False,
        "roe_pct": 6.0,
        "market_cap": 8e9,
        "float_shares": 6e7,
        "inst_ownership_pct": 12.0,
        "days_to_earnings": 5,
    }
    m = score_minervini_sepa(tech, _tt_pass(), fund)
    o = score_oneil_canslim(tech, _tt_pass(), fund, sector_rs_delta=8.0)
    rec = classify_stock_recommendation(m, o, fund)
    assert m["score"] >= 80
    assert o["score"] <= 68
    assert rec["badge"] == "Minervini Pick"
    assert rec["is_split"] is True
    assert "3-yr" in rec["split_reason"] or "ROE" in rec["split_reason"]
    assert rec["earnings_warning_days"] == 5
    assert o["letters"]["N"]["manual_check"] == "Manual check"
    assert o["letters"]["I"]["label"] == "Inst. % (snapshot)"


def test_mature_compounder_can_be_oneil_pick_and_split():
    tech = _base_tech(rs=90, atr_r=1.05, vol_dry=1.10, up_down=1.25, pct_high=5.0, sma200_4m=False)
    fund = {
        "code_33": False,
        "eps_accelerating_3q": False,
        "sales_accelerating_3q": False,
        "margin_expanding_3q": False,
        "latest_q_eps_yoy": 28.0,
        "latest_q_sales_yoy": 26.0,
        "annual_eps_3yr_cagr": 35.0,
        "annual_eps_consistent_3yr": True,
        "roe_pct": 24.0,
        "market_cap": 200e9,
        "float_shares": 8e7,
        "inst_ownership_pct": 62.0,
        "days_to_earnings": 35,
    }
    m = score_minervini_sepa(tech, _tt_pass(), fund)
    o = score_oneil_canslim(tech, _tt_pass(), fund, sector_rs_delta=6.0)
    rec = classify_stock_recommendation(m, o, fund)
    assert o["score"] >= 75
    assert rec["badge"] == "O'Neil Pick"
    assert rec["is_split"] is True


def test_elite_leader_is_both_recommend():
    tech = _base_tech(rs=96)
    fund = {
        "code_33": True,
        "eps_accelerating_3q": True,
        "sales_accelerating_3q": True,
        "margin_expanding_3q": True,
        "latest_q_eps_yoy": 60.0,
        "latest_q_sales_yoy": 35.0,
        "annual_eps_3yr_cagr": 45.0,
        "annual_eps_consistent_3yr": True,
        "roe_pct": 28.0,
        "market_cap": 25e9,
        "float_shares": 1e8,
        "inst_ownership_pct": 55.0,
        "days_to_earnings": 40,
    }
    m = score_minervini_sepa(tech, _tt_pass(), fund)
    o = score_oneil_canslim(tech, _tt_pass(), fund, sector_rs_delta=10.0)
    rec = classify_stock_recommendation(m, o, fund)
    assert m["score"] >= 75 and o["score"] >= 75
    assert rec["badge"] == "Both Recommend"
    assert rec["earnings_warning_days"] is None


def test_missing_fundamentals_graceful_stage2_only():
    # Review Focus #4: completely missing fundamentals -> no crash, Stage 2 Only
    tech = _base_tech(rs=85)
    fund = {
        "code_33": False,
        "eps_accelerating_3q": False,
        "sales_accelerating_3q": False,
        "margin_expanding_3q": False,
        "latest_q_eps_yoy": None,
        "latest_q_sales_yoy": None,
        "annual_eps_3yr_cagr": None,
        "annual_eps_consistent_3yr": False,
        "roe_pct": None,
        "market_cap": None,
        "float_shares": None,
        "inst_ownership_pct": None,
        "days_to_earnings": None,
    }
    m = score_minervini_sepa(tech, _tt_pass(), fund)
    o = score_oneil_canslim(tech, _tt_pass(), fund, None)
    rec = classify_stock_recommendation(m, o, fund)
    assert rec["badge"] == "Stage 2 Only"


def test_zero_up_down_volume_does_not_default_to_one():
    tech = _base_tech(rs=85, up_down=0.0, atr_r=1.0, vol_dry=1.0)
    fund = {
        "code_33": False,
        "eps_accelerating_3q": False,
        "sales_accelerating_3q": False,
        "margin_expanding_3q": False,
        "latest_q_eps_yoy": None,
        "latest_q_sales_yoy": None,
        "annual_eps_3yr_cagr": None,
        "annual_eps_consistent_3yr": False,
        "roe_pct": None,
        "market_cap": None,
        "float_shares": None,
        "inst_ownership_pct": None,
        "days_to_earnings": None,
    }
    o = score_oneil_canslim(tech, _tt_pass(), fund, None)
    assert o["letters"]["S"]["pts"] == 0


def test_l_score_without_sector_data_uses_only_rs():
    fund = {
        "code_33": False,
        "eps_accelerating_3q": False,
        "sales_accelerating_3q": False,
        "margin_expanding_3q": False,
        "latest_q_eps_yoy": None,
        "latest_q_sales_yoy": None,
        "annual_eps_3yr_cagr": None,
        "annual_eps_consistent_3yr": False,
        "roe_pct": None,
        "market_cap": None,
        "float_shares": None,
        "inst_ownership_pct": None,
        "days_to_earnings": None,
    }
    for rs, expected_l in [(95, 10), (85, 7), (75, 4), (65, 0)]:
        o = score_oneil_canslim(_base_tech(rs=rs), _tt_pass(), fund, sector_rs_delta=None)
        assert o["letters"]["L"]["pts"] == expected_l
        assert o["letters"]["L"]["sector_delta"] is None


