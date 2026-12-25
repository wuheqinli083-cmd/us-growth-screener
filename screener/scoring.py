from __future__ import annotations

from typing import Any


def score_minervini_sepa(tech: dict[str, Any], tt: dict[str, Any], fund: dict[str, Any]) -> dict[str, Any]:
    rs = tech["rs_est"] if tech.get("rs_est") is not None else 0
    pct_high = tech.get("pct_from_52w_high")
    sma200_4m_up = bool(tech.get("sma200_4m_up"))

    # 1. Stage 2 trend & RS velocity (35 pts)
    if rs >= 95:
        rs_pts = 20
    elif rs >= 90:
        rs_pts = 17
    elif rs >= 85:
        rs_pts = 14
    elif rs >= 80:
        rs_pts = 10
    elif rs >= 70:
        rs_pts = 6
    else:
        rs_pts = 0

    slope_pts = 7 if sma200_4m_up else (4 if tt.get("passed_all") else 1)

    if pct_high is None:
        high_pts = 0
    elif pct_high <= 5.0:
        high_pts = 8
    elif pct_high <= 15.0:
        high_pts = 6
    elif pct_high <= 25.0:
        high_pts = 3
    else:
        high_pts = 0

    trend_pts = rs_pts + slope_pts + high_pts

    # 2. Recent quarterly growth & Code 33 acceleration (40 pts)
    q_eps = fund.get("latest_q_eps_yoy")
    q_sales = fund.get("latest_q_sales_yoy")
    eps_acc = bool(fund.get("eps_accelerating_3q"))
    sales_acc = bool(fund.get("sales_accelerating_3q"))
    margin_exp = bool(fund.get("margin_expanding_3q"))
    code_33 = bool(fund.get("code_33"))

    if q_eps is None:
        q_eps_pts = 0
    elif q_eps >= 50.0:
        q_eps_pts = 13
    elif q_eps >= 25.0:
        q_eps_pts = 10
    elif q_eps >= 15.0:
        q_eps_pts = 5
    else:
        q_eps_pts = 0

    if q_sales is None:
        q_sales_pts = 0
    elif q_sales >= 25.0:
        q_sales_pts = 9
    elif q_sales >= 20.0:
        q_sales_pts = 7
    elif q_sales >= 10.0:
        q_sales_pts = 3
    else:
        q_sales_pts = 0

    accel_pts = (6 if eps_acc else 0) + (4 if sales_acc else 0) + (4 if margin_exp else 0) + (4 if code_33 else 0)
    fund_pts = q_eps_pts + q_sales_pts + accel_pts

    # 3. Supply demand, tightness proxy & nimble cap (25 pts)
    up_down = tech.get("up_down_vol_ratio_50d")
    if up_down is None:
        vol_pts = 0
    elif up_down >= 1.5:
        vol_pts = 8
    elif up_down >= 1.2:
        vol_pts = 5
    elif up_down >= 1.0:
        vol_pts = 2
    else:
        vol_pts = 0

    atr_r = tech["atr_contraction_ratio"] if tech.get("atr_contraction_ratio") is not None else 1.0
    vol_dry = tech["vol_dryup_ratio"] if tech.get("vol_dryup_ratio") is not None else 1.0
    atr_pts = 5 if atr_r <= 0.75 else (3 if atr_r <= 0.90 else 0)
    dry_pts = 5 if vol_dry <= 0.80 else (3 if vol_dry <= 0.95 else 0)

    mcap = fund.get("market_cap")
    if mcap is None:
        cap_pts = 0
    elif mcap < 20e9:
        cap_pts = 7
    elif mcap < 50e9:
        cap_pts = 5
    elif mcap < 150e9:
        cap_pts = 2
    else:
        cap_pts = 0

    supply_pts = vol_pts + atr_pts + dry_pts + cap_pts
    total = min(100, trend_pts + fund_pts + supply_pts)

    breakdown = [
        {"label": "Stage 2 Trend & RS Velocity", "pts": trend_pts, "max": 35},
        {"label": "Recent Qtr Growth & Code 33", "pts": fund_pts, "max": 40},
        {"label": "Accumulation, Tightness & Cap", "pts": supply_pts, "max": 25},
    ]
    return {"score": total, "code_33": code_33, "breakdown": breakdown}


def score_oneil_canslim(
    tech: dict[str, Any], tt: dict[str, Any], fund: dict[str, Any], sector_rs_delta: float | None = None
) -> dict[str, Any]:
    # C: Current quarterly EPS >= 25%, accel, Sales >= 25% (25 pts)
    q_eps = fund.get("latest_q_eps_yoy")
    q_sales = fund.get("latest_q_sales_yoy")
    eps_acc = bool(fund.get("eps_accelerating_3q"))

    c_eps = 12 if (q_eps is not None and q_eps >= 50.0) else (9 if (q_eps is not None and q_eps >= 25.0) else (4 if (q_eps is not None and q_eps >= 15.0) else 0))
    c_acc = 5 if eps_acc else 0
    c_sales = 8 if (q_sales is not None and q_sales >= 25.0) else (4 if (q_sales is not None and q_sales >= 15.0) else 0)
    c_pts = c_eps + c_acc + c_sales

    # A: 3-yr annual EPS >= 25% + consistency + ROE >= 17% (25 pts)
    cagr = fund.get("annual_eps_3yr_cagr")
    consistent = bool(fund.get("annual_eps_consistent_3yr"))
    roe = fund.get("roe_pct")

    a_cagr = 10 if (cagr is not None and cagr >= 25.0) else (5 if (cagr is not None and cagr >= 15.0) else 0)
    a_cons = 7 if consistent else 0
    a_roe = 8 if (roe is not None and roe >= 17.0) else (3 if (roe is not None and roe >= 12.0) else 0)
    a_pts = a_cagr + a_cons + a_roe

    # N: New high proximity (10 pts; qualitative catalyst Manual check)
    pct_high = tech.get("pct_from_52w_high")
    n_pts = 10 if (pct_high is not None and pct_high <= 5.0) else (7 if (pct_high is not None and pct_high <= 15.0) else (4 if (pct_high is not None and pct_high <= 25.0) else 0))

    # S: Supply & demand (15 pts)
    up_down = tech.get("up_down_vol_ratio_50d")
    if up_down is None:
        s_vol = 0
    elif up_down >= 1.5:
        s_vol = 9
    elif up_down >= 1.2:
        s_vol = 6
    elif up_down >= 1.0:
        s_vol = 3
    else:
        s_vol = 0
    flt = fund.get("float_shares")
    s_flt = 6 if (flt is not None and flt < 1e8) else (4 if (flt is not None and flt < 3e8) else (2 if (flt is not None and flt < 1e9) else 0))
    s_pts = s_vol + s_flt

    # L: Leader RS & sector relative strength (15 pts)
    rs = tech["rs_est"] if tech.get("rs_est") is not None else 0
    l_rs = 10 if rs >= 90 else (7 if rs >= 80 else (4 if rs >= 70 else 0))
    l_sec = 5 if (sector_rs_delta is not None and sector_rs_delta >= 5.0) else (3 if (sector_rs_delta is not None and sector_rs_delta > 0) else 0)
    l_pts = l_rs + l_sec

    # I: Institutional sponsorship 20-85% (10 pts)
    inst = fund.get("inst_ownership_pct")
    if inst is None:
        i_pts = 0
    elif 20.0 <= inst <= 85.0:
        i_pts = 10
    elif 10.0 <= inst < 20.0 or 85.0 < inst <= 95.0:
        i_pts = 2
    else:
        i_pts = 0

    total = min(100, c_pts + a_pts + n_pts + s_pts + l_pts + i_pts)
    letters = {
        "C": {"pts": c_pts, "max": 25, "label": "Current Q EPS & Sales", "eps_yoy": q_eps, "sales_yoy": q_sales},
        "A": {"pts": a_pts, "max": 25, "label": "Annual 3-Yr EPS & ROE >= 17%", "cagr": cagr, "roe_pct": roe},
        "N": {"pts": n_pts, "max": 10, "label": "New 52w High Proximity", "manual_check": "Manual check"},
        "S": {"pts": s_pts, "max": 15, "label": "Up/Down Vol & Float", "up_down": up_down, "float_shares": flt},
        "L": {"pts": l_pts, "max": 15, "label": "RS (est.) & Industry Leader", "rs_est": rs, "sector_delta": sector_rs_delta},
        "I": {"pts": i_pts, "max": 10, "label": "Inst. % (snapshot)", "value": inst},
    }
    return {"score": total, "letters": letters}


def classify_stock_recommendation(
    minervini: dict[str, Any], oneil: dict[str, Any], fund: dict[str, Any]
) -> dict[str, Any]:
    m_score = int(minervini["score"])
    o_score = int(oneil["score"])
    diff = m_score - o_score

    if m_score >= 75 and o_score >= 75:
        badge = "Both Recommend"
    elif m_score >= 75:
        badge = "Minervini Pick"
    elif o_score >= 75:
        badge = "O'Neil Pick"
    else:
        badge = "Stage 2 Only"

    code_33 = bool(minervini.get("code_33"))

    is_split = False
    split_reason: str | None = None
    if abs(diff) >= 15 and (m_score >= 75 or o_score >= 75):
        is_split = True
        if diff >= 15:
            gaps = []
            if not fund.get("annual_eps_consistent_3yr"):
                gaps.append("3-yr annual EPS")
            if fund.get("roe_pct") is None or fund["roe_pct"] < 17.0:
                gaps.append("ROE >= 17%")
            if fund.get("inst_ownership_pct") is not None and fund["inst_ownership_pct"] < 20.0:
                gaps.append("Inst. < 20%")
            gap_txt = " & ".join(gaps) if gaps else "CAN SLIM A/I"
            lead = "Code 33 quarterly surge" if code_33 else "Strong SEPA trend & recent Q"
            m_tag = "Minervini ✓" if m_score >= 75 else f"Minervini {m_score}"
            o_clause = (
                f"trails on {gap_txt} (O'Neil {o_score})"
                if o_score >= 75
                else f"misses {gap_txt} (O'Neil ✗)"
            )
            split_reason = f"{lead} ({m_tag}), {o_clause}."
        else:
            o_tag = "O'Neil ✓" if o_score >= 75 else f"O'Neil {o_score}"
            m_clause = (
                f"lower SEPA tightness/Code 33 (Minervini {m_score})"
                if m_score >= 75
                else "lacks tight contraction or Code 33 surge (Minervini ✗)"
            )
            split_reason = f"Strong 3-yr EPS & ROE compounder ({o_tag}), {m_clause}."

    dte = fund.get("days_to_earnings")
    earnings_warning_days = int(dte) if dte is not None and 0 <= int(dte) <= 14 else None

    return {
        "badge": badge,
        "is_split": is_split,
        "split_reason": split_reason,
        "earnings_warning_days": earnings_warning_days,
    }
