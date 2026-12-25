from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import inspect
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any
import pandas as pd
import requests

logger = logging.getLogger(__name__)

from screener.fundamentals import fetch_company_fundamentals, load_sec_cik_map
from screener.market import analyze_market_direction
from screener.scoring import (
    classify_stock_recommendation,
    score_minervini_sepa,
    score_oneil_canslim,
)
from screener.state import load_state, save_state, update_list_state
from screener.technicals import (
    assign_rs_percentiles,
    compute_stock_technicals,
    evaluate_trend_template,
)
from screener.universe import fetch_us_common_universe

SMOKE_SEED_TICKERS = [
    "NVDA", "AAPL", "MSFT", "META", "AMZN", "GOOGL", "PLTR", "CRWD",
    "AVGO", "LLY", "COST", "NFLX", "NOW", "ANET", "APP", "AXON",
    "GE", "HWM", "VRT", "FIX", "WMT", "JPM", "UNH", "AMD", "TSLA",
]

DISCLAIMER = "Screening tool only — not investment advice"


def _empty_fundamentals() -> dict[str, Any]:
    return {
        "quarters": [],
        "annual_eps": [],
        "code_33": False,
        "eps_accelerating_3q": False,
        "sales_accelerating_3q": False,
        "margin_expanding_3q": False,
        "latest_q_eps_yoy": None,
        "latest_q_sales_yoy": None,
        "annual_eps_3yr_cagr": None,
        "annual_eps_consistent_3yr": False,
        "roe_pct": None,
        "sector": None,
        "industry": None,
        "market_cap": None,
        "float_shares": None,
        "inst_ownership_pct": None,
        "days_to_earnings": None,
        "fundamental_source": "[UNVERIFIED]",
        "as_of_period": None,
    }


def _sanitize_json(obj: Any) -> Any:
    import math

    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json(v) for v in obj]
    return obj


def download_ohlcv_batches(
    tickers: list[str],
    period: str = "2y",
    chunk_size: int = 50,
    batch_delay: float = 0.5,
    max_retries: int = 2,
    retry_chunk_size: int = 20,
) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    result: dict[str, pd.DataFrame] = {}
    unique_tickers = list(dict.fromkeys(tickers))

    def _download_chunks(target_tickers: list[str], c_size: int, delay: float) -> None:
        for idx, i in enumerate(range(0, len(target_tickers), c_size)):
            if idx > 0 and delay > 0:
                time.sleep(delay)
            chunk = target_tickers[i : i + c_size]
            try:
                raw = yf.download(
                    chunk if len(chunk) > 1 else chunk[0],
                    period=period,
                    group_by="ticker",
                    threads=True,
                    progress=False,
                    auto_adjust=True,
                )
            except Exception:
                continue
            if raw is None or raw.empty:
                continue
            if isinstance(raw.columns, pd.MultiIndex):
                top_cols = set(raw.columns.get_level_values(0))
                for t in chunk:
                    if t in top_cols:
                        sub = raw[t].dropna(how="all")
                        if not sub.empty:
                            result[t] = sub
            elif len(chunk) == 1:
                sub = raw.dropna(how="all")
                if not sub.empty:
                    result[chunk[0]] = sub

    _download_chunks(unique_tickers, chunk_size, batch_delay)

    for attempt in range(max_retries):
        missing = [t for t in unique_tickers if t not in result]
        if not missing:
            break
        backoff = min(2.0 ** attempt, 4.0)
        time.sleep(backoff)
        _download_chunks(missing, retry_chunk_size, batch_delay)

    return result


def _build_stock_record(
    uni_item: dict[str, Any],
    tech: dict[str, Any],
    tt: dict[str, Any],
    fund: dict[str, Any],
    sector_rs_delta: float | None,
    state_meta: dict[str, Any] | None,
) -> dict[str, Any]:
    minervini = score_minervini_sepa(tech, tt, fund)
    oneil = score_oneil_canslim(tech, tt, fund, sector_rs_delta=sector_rs_delta)
    rec = classify_stock_recommendation(minervini, oneil, fund)

    return {
        "ticker": tech["ticker"],
        "name": uni_item.get("name") or tech["ticker"],
        "exchange": uni_item.get("exchange") or "US",
        "sector": fund.get("sector"),
        "industry": fund.get("industry"),
        "close": tech["close"],
        "daily_change_pct": tech["daily_change_pct"],
        "rs_est": tech["rs_est"],
        "pct_from_52w_high": tech["pct_from_52w_high"],
        "pct_above_52w_low": tech["pct_above_52w_low"],
        "up_down_vol_ratio_50d": tech["up_down_vol_ratio_50d"],
        "atr_contraction_ratio": tech["atr_contraction_ratio"],
        "vol_dryup_ratio": tech["vol_dryup_ratio"],
        "minervini_score": minervini["score"],
        "oneil_score": oneil["score"],
        "badge": rec["badge"],
        "code_33": minervini["code_33"],
        "is_split": rec["is_split"],
        "split_reason": rec["split_reason"],
        "earnings_warning_days": rec["earnings_warning_days"],
        "is_new_today": state_meta["is_new_today"] if state_meta else False,
        "days_on_list": state_meta["days_on_list"] if state_meta else 0,
        "first_seen": state_meta["first_seen"] if state_meta else None,
        "trend_template": tt,
        "minervini_breakdown": minervini["breakdown"],
        "oneil_letters": oneil["letters"],
        "fundamentals": {
            "quarters": fund.get("quarters", []),
            "annual_eps": fund.get("annual_eps", []),
            "latest_q_eps_yoy": fund.get("latest_q_eps_yoy"),
            "latest_q_sales_yoy": fund.get("latest_q_sales_yoy"),
            "annual_eps_3yr_cagr": fund.get("annual_eps_3yr_cagr"),
            "annual_eps_consistent_3yr": fund.get("annual_eps_consistent_3yr"),
            "roe_pct": fund.get("roe_pct"),
            "market_cap": fund.get("market_cap"),
            "float_shares": fund.get("float_shares"),
            "inst_ownership_pct": fund.get("inst_ownership_pct"),
            "days_to_earnings": fund.get("days_to_earnings"),
            "fundamental_source": fund.get("fundamental_source", "[UNVERIFIED]"),
            "as_of_period": fund.get("as_of_period"),
        },
        "price_source": tech.get("source", "Yahoo Finance"),
        "price_as_of": tech.get("as_of_date"),
    }


def _fetch_benchmarks_with_retry() -> dict[str, pd.DataFrame]:
    bench: dict[str, pd.DataFrame] = {}
    missing = ["^GSPC", "^IXIC"]
    for _ in range(2):
        fetched = download_ohlcv_batches(missing)
        bench.update(fetched)
        missing = [s for s in ("^GSPC", "^IXIC") if s not in bench or bench[s].empty]
        if not missing:
            break
    return bench


class PipelineAbortError(RuntimeError):
    """Raised when benchmark data is missing or download failure rate exceeds threshold."""


def run_pipeline(
    output_json: Path,
    state_path: Path,
    limit: int | None = None,
    smoke: bool = False,
) -> dict[str, Any]:
    session = requests.Session()
    universe = fetch_us_common_universe(session=session)
    universe_total = len(universe)

    if smoke:
        seed_set = set(SMOKE_SEED_TICKERS)
        seeded = [u for u in universe if u["ticker"] in seed_set]
        if seeded:
            universe = seeded
        else:
            universe = universe[:25]
    if limit is not None and limit > 0:
        universe = universe[:limit]

    uni_by_ticker = {u["ticker"]: u for u in universe}
    bench_map = _fetch_benchmarks_with_retry()
    stock_symbols = [u["ticker"] for u in universe]
    ohlcv_map = download_ohlcv_batches(stock_symbols) if stock_symbols else {}

    spx_df = bench_map.get("^GSPC", pd.DataFrame())
    ixic_df = bench_map.get("^IXIC", pd.DataFrame())
    if spx_df.empty or ixic_df.empty:
        missing_bench = [s for s, d in (("^GSPC", spx_df), ("^IXIC", ixic_df)) if d.empty]
        raise PipelineAbortError(f"Missing benchmark data: {', '.join(missing_bench)}")

    failed_downloads_set = {t for t in stock_symbols if t not in ohlcv_map}
    if stock_symbols and (len(failed_downloads_set) / len(stock_symbols)) > 0.2:
        fail_rate = len(failed_downloads_set) / len(stock_symbols)
        raise PipelineAbortError(
            f"Too many download failures: {len(failed_downloads_set)}/{len(stock_symbols)} ({fail_rate:.1%} > 20%)"
        )

    liquid_records: list[dict[str, Any]] = []
    for u in universe:
        t = u["ticker"]
        df = ohlcv_map.get(t)
        if df is None:
            continue
        tech = compute_stock_technicals(t, df)
        if tech is not None:
            liquid_records.append(tech)

    assign_rs_percentiles(liquid_records)

    main_candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
    near_miss_candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
    new_highs = 0
    new_lows = 0

    for tech in liquid_records:
        if tech.get("is_new_52w_high"):
            new_highs += 1
        if tech.get("is_new_52w_low"):
            new_lows += 1
        tt = evaluate_trend_template(tech)
        if tt["passed_all"]:
            main_candidates.append((tech, tt))
        elif tt["passed_count"] == 7:
            near_miss_candidates.append((tech, tt))

    liquid_count = len(liquid_records)
    stage2_count = len(main_candidates)
    pct_stage2 = round((stage2_count / liquid_count) * 100.0, 2) if liquid_count > 0 else 0.0
    breadth = {
        "pct_stage2": pct_stage2,
        "net_new_highs": new_highs - new_lows,
        "new_highs": new_highs,
        "new_lows": new_lows,
        "liquid_count": liquid_count,
        "stage2_count": stage2_count,
    }
    market = analyze_market_direction(spx_df, ixic_df, breadth)

    # Stage 2 fundamentals ONLY for 8/8 and 7/8 candidates
    stage2_pairs = list(main_candidates) + list(near_miss_candidates)
    stage2_tickers = [t["ticker"] for t, _ in stage2_pairs]
    tech_by_ticker = {t["ticker"]: t for t, _ in stage2_pairs}
    cik_map = load_sec_cik_map(session=session) if stage2_tickers else {}

    fetch_params = inspect.signature(fetch_company_fundamentals).parameters
    accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in fetch_params.values())
    accepts_close = accepts_var_kw or "close_price" in fetch_params
    accepts_runtime = accepts_var_kw or "runtime_state" in fetch_params
    yf_runtime_state: dict[str, Any] = {}

    info_attempted = len(stage2_tickers)
    info_succeeded = 0
    info_failed = 0
    info_errors: dict[str, int] = {}

    fund_by_ticker: dict[str, dict[str, Any]] = {}
    for ticker in stage2_tickers:
        t_close = tech_by_ticker[ticker].get("close")
        kwargs: dict[str, Any] = {"session": session}
        if accepts_close:
            kwargs["close_price"] = t_close
        if accepts_runtime:
            kwargs["runtime_state"] = yf_runtime_state
        try:
            fund = fetch_company_fundamentals(ticker, cik_map, **kwargs)
        except Exception as exc:
            err_key = type(exc).__name__
            logger.warning("Fundamentals fetch failed for %s: %s", ticker, err_key)
            info_errors[err_key] = info_errors.get(err_key, 0) + 1
            info_failed += 1
            fund_by_ticker[ticker] = _empty_fundamentals()
            continue

        if fund.get("market_cap") is None and fund.get("shares_outstanding") and t_close and t_close > 0:
            fund["market_cap"] = round(float(fund["shares_outstanding"]) * float(t_close), 2)

        meta = fund.get("_info_meta")
        if isinstance(meta, dict):
            ok = bool(meta.get("ok"))
            err_name = meta.get("error")
        else:
            ok = any(
                fund.get(k) is not None
                for k in ("sector", "industry", "market_cap", "float_shares", "inst_ownership_pct")
            )
            err_name = None if ok else "EmptyInfo"

        if ok:
            info_succeeded += 1
        else:
            info_failed += 1
            if err_name:
                info_errors[str(err_name)] = info_errors.get(str(err_name), 0) + 1

        fund_by_ticker[ticker] = fund

    info_coverage_pct = round((info_succeeded / info_attempted) * 100.0, 1) if info_attempted else 100.0

    as_of_date = market.get("as_of") or (liquid_records[0]["as_of_date"] if liquid_records else datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    prev_state = load_state(state_path)
    today_main_tickers = [t["ticker"] for t, _ in main_candidates]
    new_state, state_meta_map = update_list_state(
        prev_state, today_main_tickers, as_of_date, failed_downloads=failed_downloads_set
    )

    main_list: list[dict[str, Any]] = []
    for tech, tt in main_candidates:
        t = tech["ticker"]
        fund = fund_by_ticker.get(t, _empty_fundamentals())
        main_list.append(
            _build_stock_record(uni_by_ticker[t], tech, tt, fund, None, state_meta_map.get(t))
        )

    main_list.sort(
        key=lambda x: (max(x["minervini_score"], x["oneil_score"]), x["rs_est"] or 0),
        reverse=True,
    )

    near_miss_watch: list[dict[str, Any]] = []
    for tech, tt in near_miss_candidates:
        t = tech["ticker"]
        fund = fund_by_ticker.get(t, _empty_fundamentals())
        near_miss_watch.append(
            _build_stock_record(uni_by_ticker[t], tech, tt, fund, None, None)
        )

    near_miss_watch.sort(
        key=lambda x: (max(x["minervini_score"], x["oneil_score"]), x["rs_est"] or 0),
        reverse=True,
    )

    now_utc = datetime.now(timezone.utc)
    now_hkt = now_utc + timedelta(hours=8)
    snapshot = _sanitize_json(
        {
            "generated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "generated_at_hkt": now_hkt.strftime("%Y-%m-%d %H:%M HKT"),
            "as_of_date": as_of_date,
            "universe_stats": {
                "universe_total": universe_total,
                "scanned": liquid_count,
                "passed_stage2": stage2_count,
                "near_miss": len(near_miss_watch),
                "failed_downloads": len(failed_downloads_set),
                "info_attempted": info_attempted,
                "info_succeeded": info_succeeded,
                "info_failed": info_failed,
                "info_coverage_pct": info_coverage_pct,
                "info_errors": info_errors,
            },
            "market": market,
            "main_list": main_list,
            "near_miss_watch": near_miss_watch,
            "disclaimer": DISCLAIMER,
        }
    )

    output_json.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = output_json.with_suffix(".tmp")
    tmp_out.write_text(json.dumps(snapshot, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    tmp_out.replace(output_json)
    save_state(state_path, new_state)
    return snapshot


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Run US Growth Stock Screener pipeline.")
    parser.add_argument("--out", type=Path, default=Path("data/latest.json"))
    parser.add_argument("--state", type=Path, default=Path("data/state.json"))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args(argv)
    try:
        snap = run_pipeline(args.out, args.state, limit=args.limit, smoke=args.smoke)
    except PipelineAbortError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    stats = snap["universe_stats"]
    print(
        f"As of {snap['as_of_date']}: scanned={stats['scanned']}, "
        f"main={stats['passed_stage2']}, near_miss={stats['near_miss']}, "
        f"info={stats.get('info_succeeded', 0)}/{stats.get('info_attempted', 0)} "
        f"({stats.get('info_coverage_pct', 0.0)}%)"
    )
    if stats.get("info_errors"):
        logger.warning("Metadata .info errors summary: %s", stats["info_errors"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
