from __future__ import annotations

from typing import Any
import numpy as np
import pandas as pd


def _normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = out.columns.get_level_values(0)
    cols = {c: str(c).strip() for c in out.columns}
    out = out.rename(columns=cols)
    required = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in out.columns]
    if "Close" not in required or "Volume" not in required:
        return pd.DataFrame()
    out = out.dropna(subset=["Close", "Volume"])
    out = out[np.isfinite(out["Close"]) & np.isfinite(out["Volume"]) & (out["Close"] > 0)]
    for col in ("High", "Low"):
        if col in out.columns:
            bad = ~np.isfinite(out[col]) | (out[col] <= 0)
            if bad.any():
                out[col] = out[col].where(~bad, out["Close"])
    return out


def compute_stock_technicals(ticker: str, df: pd.DataFrame) -> dict[str, Any] | None:
    clean = _normalize_ohlcv(df)
    if len(clean) < 220:
        return None

    close = clean["Close"].astype(float)
    high = clean["High"].astype(float) if "High" in clean.columns else close
    low = clean["Low"].astype(float) if "Low" in clean.columns else close
    vol = clean["Volume"].astype(float)

    latest_close = float(close.iloc[-1])
    if latest_close <= 10.0:
        return None

    avg_vol_50d = float(vol.iloc[-50:].mean())
    avg_dollar_vol_50d = float((close.iloc[-50:] * vol.iloc[-50:]).mean())
    if not np.isfinite(avg_dollar_vol_50d) or avg_dollar_vol_50d <= 20_000_000.0:
        return None

    prev_close = float(close.iloc[-2])
    daily_change_pct = ((latest_close / prev_close) - 1.0) * 100.0 if prev_close > 0 else 0.0

    sma50 = float(close.iloc[-50:].mean())
    sma150 = float(close.iloc[-150:].mean())
    sma200_series = close.rolling(200).mean()
    sma200 = float(sma200_series.iloc[-1])
    if not np.isfinite(sma200):
        return None

    idx_1m = -22 if len(sma200_series) >= 222 else 199
    sma200_1m_val = float(sma200_series.iloc[idx_1m])
    sma200_1m_up = bool(np.isfinite(sma200_1m_val) and sma200 > sma200_1m_val)

    sma200_4m_up = False
    if len(sma200_series) >= 285:
        val_4m = float(sma200_series.iloc[-85])
        sma200_4m_up = bool(np.isfinite(val_4m) and sma200 > val_4m)

    lookback_52w = min(252, len(clean))
    low_52w = float(low.iloc[-lookback_52w:].min())
    high_52w = float(high.iloc[-lookback_52w:].max())
    pct_above_52w_low = ((latest_close / low_52w) - 1.0) * 100.0 if low_52w > 0 else 0.0
    pct_from_52w_high = (1.0 - (latest_close / high_52w)) * 100.0 if high_52w > 0 else 100.0

    prior_251_high = float(high.iloc[-lookback_52w:-1].max()) if lookback_52w > 1 else high_52w
    prior_251_low = float(low.iloc[-lookback_52w:-1].min()) if lookback_52w > 1 else low_52w
    is_new_52w_high = bool(float(high.iloc[-1]) >= prior_251_high)
    is_new_52w_low = bool(float(low.iloc[-1]) <= prior_251_low)

    def _ret(sessions: int) -> float:
        idx = max(0, len(close) - 1 - sessions)
        base = float(close.iloc[idx])
        return ((latest_close / base) - 1.0) if base > 0 else 0.0

    raw_rs = 0.40 * _ret(63) + 0.20 * _ret(126) + 0.20 * _ret(189) + 0.20 * _ret(252)

    close_51 = close.iloc[-51:]
    vol_50 = vol.iloc[-50:]
    diffs = close_51.diff().iloc[1:]
    up_vol = float(vol_50[diffs > 0].sum())
    down_vol = float(vol_50[diffs < 0].sum())
    if down_vol > 0:
        up_down_vol_ratio_50d = round(min(up_vol / down_vol, 9.99), 2)
    elif up_vol > 0:
        up_down_vol_ratio_50d = 9.99
    else:
        up_down_vol_ratio_50d = 1.0

    prev_c = close.shift(1)
    tr = pd.concat(
        [
            (high - low).abs(),
            (high - prev_c).abs(),
            (low - prev_c).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr10 = float(tr.iloc[-10:].mean())
    atr50 = float(tr.iloc[-50:].mean())
    atr_contraction_ratio = (
        round(atr10 / atr50, 3)
        if (np.isfinite(atr10) and np.isfinite(atr50) and atr50 > 0)
        else 1.0
    )

    avg_vol_10d = float(vol.iloc[-10:].mean())
    vol_dryup_ratio = (
        round(avg_vol_10d / avg_vol_50d, 3)
        if (np.isfinite(avg_vol_10d) and np.isfinite(avg_vol_50d) and avg_vol_50d > 0)
        else 1.0
    )

    last_idx = clean.index[-1]
    as_of_date = last_idx.strftime("%Y-%m-%d") if hasattr(last_idx, "strftime") else str(last_idx)[:10]

    return {
        "ticker": ticker,
        "close": round(latest_close, 2),
        "daily_change_pct": round(daily_change_pct, 2),
        "avg_vol_50d": round(avg_vol_50d, 0),
        "avg_dollar_vol_50d": round(avg_dollar_vol_50d, 0),
        "sma50": round(sma50, 2),
        "sma150": round(sma150, 2),
        "sma200": round(sma200, 2),
        "sma200_1m_up": sma200_1m_up,
        "sma200_4m_up": sma200_4m_up,
        "low_52w": round(low_52w, 2),
        "high_52w": round(high_52w, 2),
        "pct_above_52w_low": round(pct_above_52w_low, 2),
        "pct_from_52w_high": round(pct_from_52w_high, 2),
        "raw_rs": round(raw_rs, 6),
        "rs_est": None,
        "up_down_vol_ratio_50d": up_down_vol_ratio_50d,
        "atr_contraction_ratio": atr_contraction_ratio,
        "vol_dryup_ratio": vol_dryup_ratio,
        "is_new_52w_high": is_new_52w_high,
        "is_new_52w_low": is_new_52w_low,
        "as_of_date": as_of_date,
        "source": "Yahoo Finance",
    }


def assign_rs_percentiles(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    n = len(records)
    if n == 0:
        return records
    if n == 1:
        records[0]["rs_est"] = 99
        return records

    indexed = sorted(enumerate(records), key=lambda item: item[1]["raw_rs"])
    for rank_pos, (orig_idx, _) in enumerate(indexed):
        score = int(1 + round(98 * rank_pos / (n - 1)))
        records[orig_idx]["rs_est"] = max(1, min(99, score))
    return records


def evaluate_trend_template(rec: dict[str, Any]) -> dict[str, Any]:
    close = rec["close"]
    sma50 = rec["sma50"]
    sma150 = rec["sma150"]
    sma200 = rec["sma200"]
    rs_est = rec.get("rs_est")
    pct_low = rec["pct_above_52w_low"]
    pct_high = rec["pct_from_52w_high"]

    rules = [
        {
            "id": "R1",
            "label": "Price > 150d & 200d SMAs",
            "passed": bool(close > sma150 and close > sma200),
            "detail": f"${close:.2f} vs 150d ${sma150:.2f} / 200d ${sma200:.2f}",
        },
        {
            "id": "R2",
            "label": "150d SMA > 200d SMA",
            "passed": bool(sma150 > sma200),
            "detail": f"150d ${sma150:.2f} vs 200d ${sma200:.2f}",
        },
        {
            "id": "R3",
            "label": "200d SMA trending up >= 1 mo",
            "passed": bool(rec.get("sma200_1m_up")),
            "detail": "1m rising" + (" (4m+ rising)" if rec.get("sma200_4m_up") else ""),
        },
        {
            "id": "R4",
            "label": "50d SMA > 150d & 200d SMAs",
            "passed": bool(sma50 > sma150 and sma50 > sma200),
            "detail": f"50d ${sma50:.2f} vs 150d ${sma150:.2f}",
        },
        {
            "id": "R5",
            "label": "Price > 50d SMA",
            "passed": bool(close > sma50),
            "detail": f"${close:.2f} vs 50d ${sma50:.2f}",
        },
        {
            "id": "R6",
            "label": ">= 25% above 52w low (2017 rule)",
            "passed": bool(pct_low >= 25.0),
            "detail": f"+{pct_low:.1f}% above 52w low",
        },
        {
            "id": "R7",
            "label": "Within 25% of 52w high",
            "passed": bool(pct_high <= 25.0),
            "detail": f"-{pct_high:.1f}% from 52w high",
        },
        {
            "id": "R8",
            "label": "RS (est.) >= 80 (O'Neil L / Minervini 70+)",
            "passed": bool(rs_est is not None and rs_est >= 80),
            "detail": f"RS (est.) {rs_est if rs_est is not None else '—'}",
        },
    ]

    failed_rules = [f"{r['id']}: {r['label']} ({r['detail']})" for r in rules if not r["passed"]]
    passed_count = sum(1 for r in rules if r["passed"])
    return {
        "passed_count": passed_count,
        "passed_all": passed_count == 8,
        "rules": rules,
        "failed_rules": failed_rules,
        "meets_2013_low_30pct": bool(pct_low >= 30.0),
        "within_15pct_high": bool(pct_high <= 15.0),
    }
