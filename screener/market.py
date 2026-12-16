from __future__ import annotations

from typing import Any
import numpy as np
import pandas as pd


def _clean_index_df(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = out.columns.get_level_values(0)
    out = out.dropna(subset=["Close", "Volume"])
    return out[out["Close"] > 0]


def _fmt_date(idx_val: Any) -> str:
    return idx_val.strftime("%Y-%m-%d") if hasattr(idx_val, "strftime") else str(idx_val)[:10]


def count_distribution_days(df: pd.DataFrame, window: int = 25) -> dict[str, Any]:
    clean = _clean_index_df(df)
    if len(clean) < 2:
        return {"count": 0, "dates": [], "latest_close": 0.0}

    tail = clean.iloc[-(window + 1) :]
    closes = tail["Close"].astype(float).to_numpy()
    vols = tail["Volume"].astype(float).to_numpy()
    dates = [_fmt_date(idx) for idx in tail.index]

    active_dates: list[str] = []
    start_i = 1 if len(tail) == window + 1 else 1
    for i in range(start_i, len(closes)):
        ret = (closes[i] / closes[i - 1]) - 1.0 if closes[i - 1] > 0 else 0.0
        if ret <= -0.002 and vols[i] > vols[i - 1]:
            expired = any(closes[j] >= closes[i] * 1.05 for j in range(i + 1, len(closes)))
            if not expired:
                active_dates.append(dates[i])

    return {
        "count": len(active_dates),
        "dates": active_dates,
        "latest_close": round(float(closes[-1]), 2),
    }


def detect_follow_through_day(df: pd.DataFrame) -> dict[str, Any]:
    clean = _clean_index_df(df)
    if len(clean) < 6:
        return {"has_ftd": False, "ftd_date": None, "rally_day": 0}

    recent = clean.iloc[-min(25, len(clean)) :]
    closes = recent["Close"].astype(float).to_numpy()
    vols = recent["Volume"].astype(float).to_numpy()
    dates = [_fmt_date(idx) for idx in recent.index]

    low_window_start = max(0, len(closes) - 20)
    rel_low_idx = int(np.argmin(closes[low_window_start:]))
    low_idx = low_window_start + rel_low_idx
    low_close = closes[low_idx]

    rally_day = 0
    ftd_idx: int | None = None
    ftd_rally_day = 0
    for i in range(low_idx + 1, len(closes)):
        rally_day += 1
        if ftd_idx is not None and closes[i] < closes[ftd_idx]:
            ftd_idx = None
        ret = (closes[i] / closes[i - 1]) - 1.0 if closes[i - 1] > 0 else 0.0
        if ftd_idx is None and rally_day >= 4 and ret >= 0.0125 and vols[i] > vols[i - 1]:
            ftd_idx = i
            ftd_rally_day = rally_day

    if ftd_idx is not None:
        return {"has_ftd": True, "ftd_date": dates[ftd_idx], "rally_day": ftd_rally_day}
    return {"has_ftd": False, "ftd_date": None, "rally_day": rally_day}


def _index_summary(df: pd.DataFrame) -> dict[str, Any]:
    clean = _clean_index_df(df)
    dist = count_distribution_days(clean)
    ftd = detect_follow_through_day(clean)
    if clean.empty:
        return {
            "close": None,
            "above_50d": False,
            "above_150d": False,
            "above_200d": False,
            "sma200_up": False,
            "dist_days": dist["count"],
            "dist_dates": dist["dates"],
            "ftd": ftd,
            "as_of": None,
        }
    close = clean["Close"].astype(float)
    latest = float(close.iloc[-1])
    sma50 = float(close.iloc[-min(50, len(close)) :].mean())
    sma150 = float(close.iloc[-min(150, len(close)) :].mean())
    sma200_s = close.rolling(min(200, len(close))).mean()
    sma200 = float(sma200_s.iloc[-1])
    sma200_prev = float(sma200_s.iloc[max(0, len(sma200_s) - 22)])
    return {
        "close": round(latest, 2),
        "above_50d": bool(latest > sma50),
        "above_150d": bool(latest > sma150),
        "above_200d": bool(latest > sma200),
        "sma200_up": bool(np.isfinite(sma200_prev) and sma200 > sma200_prev),
        "dist_days": dist["count"],
        "dist_dates": dist["dates"],
        "ftd": ftd,
        "as_of": _fmt_date(clean.index[-1]),
    }


def analyze_market_direction(
    spx_df: pd.DataFrame, ixic_df: pd.DataFrame, breadth: dict[str, Any]
) -> dict[str, Any]:
    spx = _index_summary(spx_df)
    ixic = _index_summary(ixic_df)

    if spx["as_of"] is None and ixic["as_of"] is None:
        return {
            "oneil_status": "[UNVERIFIED]",
            "minervini_status": "[UNVERIFIED]",
            "is_split": False,
            "split_reason": None,
            "spx": spx,
            "ixic": ixic,
            "breadth": dict(breadth),
            "as_of": "",
        }

    max_dist = max(spx["dist_days"], ixic["dist_days"])
    either_below_50 = (not spx["above_50d"]) or (not ixic["above_50d"])
    both_below_200 = (not spx["above_200d"]) and (not ixic["above_200d"])
    has_ftd = bool(spx["ftd"]["has_ftd"] or ixic["ftd"]["has_ftd"])

    if (max_dist >= 5 and either_below_50) or (max_dist >= 6 and not has_ftd) or (both_below_200 and not has_ftd):
        oneil_status = "Market in Correction"
    elif max_dist >= 3 or either_below_50:
        oneil_status = "Uptrend Under Pressure"
    else:
        oneil_status = "Confirmed Uptrend"

    pct_stage2 = float(breadth.get("pct_stage2", 0.0))
    net_new_highs = int(breadth.get("net_new_highs", 0))

    if both_below_200 or pct_stage2 < 4.0:
        minervini_status = "Defensive"
    elif (
        spx["above_50d"]
        and ixic["above_50d"]
        and spx["above_200d"]
        and ixic["above_200d"]
        and pct_stage2 >= 10.0
        and net_new_highs >= 0
    ):
        minervini_status = "Risk-On"
    else:
        minervini_status = "Selective"

    is_split = False
    split_reason: str | None = None
    if oneil_status in ("Uptrend Under Pressure", "Market in Correction") and minervini_status == "Risk-On":
        is_split = True
        split_reason = (
            f"O'Neil flags {max_dist} dist days ({oneil_status}); "
            f"Minervini Stage 2 breadth is {pct_stage2:.1f}% (Risk-On)."
        )
    elif oneil_status == "Confirmed Uptrend" and minervini_status == "Defensive":
        is_split = True
        split_reason = (
            f"O'Neil shows {oneil_status}, while Minervini Stage 2 breadth is thin at {pct_stage2:.1f}% (Defensive)."
        )
    elif oneil_status == "Market in Correction" and minervini_status == "Selective":
        is_split = True
        split_reason = (
            f"O'Neil signals {oneil_status} ({max_dist} dist days) while {pct_stage2:.1f}% of stocks hold Stage 2."
        )

    as_of = spx["as_of"] or ixic["as_of"] or ""
    return {
        "oneil_status": oneil_status,
        "minervini_status": minervini_status,
        "is_split": is_split,
        "split_reason": split_reason,
        "spx": spx,
        "ixic": ixic,
        "breadth": dict(breadth),
        "as_of": as_of,
    }
