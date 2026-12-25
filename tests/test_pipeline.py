import json
from pathlib import Path
import numpy as np
import pandas as pd
import screener.pipeline as pipeline_mod


def _df(days=270, start=40.0, end=140.0, vol=2_000_000):
    dates = pd.bdate_range("2025-11-01", periods=days)
    c = np.linspace(start, end, days)
    return pd.DataFrame(
        {"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": np.full(days, vol)},
        index=dates,
    )


def test_two_stage_gating_and_error_resilience(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        pipeline_mod,
        "fetch_us_common_universe",
        lambda session=None: [
            {"ticker": "WIN", "raw_symbol": "WIN", "name": "Winner Corp", "exchange": "NASDAQ"},
            {"ticker": "FAIL", "raw_symbol": "FAIL", "name": "Fail Corp", "exchange": "NYSE"},
            {"ticker": "LAG", "raw_symbol": "LAG", "name": "Laggard Corp", "exchange": "NYSE"},
        ],
    )
    prices = {
        "^GSPC": _df(270, 5000, 6000, 1e9),
        "^IXIC": _df(270, 15000, 19000, 2e9),
        "WIN": _df(270, 40, 160, 2_000_000),
        "FAIL": _df(270, 45, 155, 2_000_000),
        "LAG": _df(270, 150, 90, 2_000_000),  # fails Trend Template -> must NOT hit Stage 2
    }
    monkeypatch.setattr(
        pipeline_mod,
        "download_ohlcv_batches",
        lambda tickers: {t: prices[t] for t in tickers if t in prices},
    )
    monkeypatch.setattr(pipeline_mod, "load_sec_cik_map", lambda session=None: {"WIN": "0000000001"})

    fetched_stage2 = []

    def fake_fetch_fund(ticker, cik_map, session=None):
        fetched_stage2.append(ticker)
        if ticker == "FAIL":
            raise RuntimeError("transient network error")
        return {
            "quarters": [],
            "annual_eps": [],
            "code_33": False,
            "eps_accelerating_3q": False,
            "sales_accelerating_3q": False,
            "margin_expanding_3q": False,
            "latest_q_eps_yoy": 40.0,
            "latest_q_sales_yoy": 30.0,
            "annual_eps_3yr_cagr": 32.0,
            "annual_eps_consistent_3yr": True,
            "roe_pct": 22.0,
            "sector": "Tech",
            "industry": "Software",
            "market_cap": 10e9,
            "float_shares": 8e7,
            "inst_ownership_pct": 55.0,
            "days_to_earnings": 30,
            "fundamental_source": "SEC EDGAR",
            "as_of_period": "2025-12-31",
        }

    monkeypatch.setattr(pipeline_mod, "fetch_company_fundamentals", fake_fetch_fund)

    out_json = tmp_path / "latest.json"
    state_json = tmp_path / "state.json"
    snap = pipeline_mod.run_pipeline(out_json, state_json)
    assert "LAG" not in fetched_stage2
    assert "WIN" in fetched_stage2
    assert "FAIL" in fetched_stage2
    assert len(snap["main_list"]) >= 1
    assert json.loads(out_json.read_text())["disclaimer"] == "Screening tool only — not investment advice"


def test_empty_survivors_bear_market_writes_valid_json(monkeypatch, tmp_path: Path):
    # Review Focus #4: 0 stocks pass Trend Template -> valid empty lists
    monkeypatch.setattr(
        pipeline_mod,
        "fetch_us_common_universe",
        lambda session=None: [{"ticker": "LAG", "raw_symbol": "LAG", "name": "Lag", "exchange": "NYSE"}],
    )
    prices = {
        "^GSPC": _df(270, 6000, 4800, 1e9),
        "^IXIC": _df(270, 19000, 15000, 2e9),
        "LAG": _df(270, 150, 90, 2_000_000),
    }
    monkeypatch.setattr(pipeline_mod, "download_ohlcv_batches", lambda tickers: prices)
    monkeypatch.setattr(pipeline_mod, "load_sec_cik_map", lambda session=None: {})

    snap = pipeline_mod.run_pipeline(tmp_path / "latest.json", tmp_path / "state.json")
    assert snap["main_list"] == []
    assert snap["near_miss_watch"] == []


def test_non_finite_floats_sanitized_and_2y_default(monkeypatch, tmp_path: Path):
    import inspect

    assert inspect.signature(pipeline_mod.download_ohlcv_batches).parameters["period"].default == "2y"

    monkeypatch.setattr(
        pipeline_mod,
        "fetch_us_common_universe",
        lambda session=None: [{"ticker": "WIN", "raw_symbol": "WIN", "name": "Win Corp", "exchange": "NASDAQ"}],
    )
    prices = {
        "^GSPC": _df(290, 5000, 6000, 1e9),
        "^IXIC": _df(290, 15000, 19000, 2e9),
        "WIN": _df(290, 40, 160, 2_000_000),
    }
    calls = []

    def flaky_download(tickers):
        calls.append(list(tickers))
        if len(calls) == 1 and "^GSPC" in tickers:
            return {}  # First benchmark fetch fails -> retry must recover it
        return {t: prices[t] for t in tickers if t in prices}

    monkeypatch.setattr(pipeline_mod, "download_ohlcv_batches", flaky_download)
    monkeypatch.setattr(pipeline_mod, "load_sec_cik_map", lambda session=None: {})
    monkeypatch.setattr(
        pipeline_mod,
        "fetch_company_fundamentals",
        lambda ticker, cik_map, session=None: {
            "quarters": [],
            "annual_eps": [],
            "code_33": False,
            "eps_accelerating_3q": False,
            "sales_accelerating_3q": False,
            "margin_expanding_3q": False,
            "latest_q_eps_yoy": float("nan"),
            "latest_q_sales_yoy": float("inf"),
            "annual_eps_3yr_cagr": None,
            "annual_eps_consistent_3yr": False,
            "roe_pct": None,
            "sector": "Tech",
            "industry": "Software",
            "market_cap": 10e9,
            "float_shares": 8e7,
            "inst_ownership_pct": 55.0,
            "days_to_earnings": None,
            "fundamental_source": "Yahoo Finance",
            "as_of_period": None,
        },
    )

    out_json = tmp_path / "latest.json"
    snap = pipeline_mod.run_pipeline(out_json, tmp_path / "state.json")
    assert snap["market"]["oneil_status"] != "[UNVERIFIED]"
    raw_text = out_json.read_text()

    def _reject_nan(val):
        raise ValueError(f"Invalid JSON constant {val}")

    parsed = json.loads(raw_text, parse_constant=_reject_nan)
    assert parsed["main_list"][0]["fundamentals"]["latest_q_eps_yoy"] is None
    assert parsed["main_list"][0]["oneil_letters"]["L"]["sector_delta"] is None
    assert parsed["main_list"][0]["oneil_letters"]["L"]["pts"] <= 10


def _multi_df(tickers: list[str]) -> pd.DataFrame:
    frames = {t: _df(10, 50.0, 60.0, 1_000_000) for t in tickers}
    return pd.concat(frames, axis=1)


def test_download_ohlcv_batches_retry_backoff_and_permanent_failure(monkeypatch):
    import yfinance as yf

    sleeps: list[float] = []
    calls = []
    monkeypatch.setattr(pipeline_mod.time, "sleep", lambda s: sleeps.append(s))

    def fake_yf_download(tickers, **kwargs):
        calls.append(tickers)
        if len(calls) == 1:
            # First pass returns 2 fewer recoverable tickers (CCC, DDD) plus PERM missing
            return _multi_df(["AAA", "BBB"])
        if len(calls) == 2:
            # First retry recovers CCC and DDD; PERM still fails
            return _multi_df(["CCC", "DDD"])
        # Second retry for PERM still fails
        return pd.DataFrame()

    monkeypatch.setattr(yf, "download", fake_yf_download)

    res = pipeline_mod.download_ohlcv_batches(
        ["AAA", "BBB", "CCC", "DDD", "PERM"],
        chunk_size=50,
        batch_delay=0.5,
        max_retries=2,
        retry_chunk_size=20,
    )
    assert set(res.keys()) == {"AAA", "BBB", "CCC", "DDD"}
    assert "PERM" not in res
    assert sleeps == [1.0, 2.0]


def test_failed_downloads_count_and_grace_period_in_state(monkeypatch, tmp_path: Path):
    universe = [
        {"ticker": f"OK{i}", "raw_symbol": f"OK{i}", "name": f"Ok {i}", "exchange": "NASDAQ"}
        for i in range(5)
    ] + [
        {"ticker": "GRACE_DL", "raw_symbol": "GRACE_DL", "name": "Grace DL", "exchange": "NYSE"},
        {"ticker": "GRACE_TECH", "raw_symbol": "GRACE_TECH", "name": "Grace Tech", "exchange": "NYSE"},
    ]
    monkeypatch.setattr(pipeline_mod, "fetch_us_common_universe", lambda session=None: universe)

    prices = {
        "^GSPC": _df(270, 5000, 6000, 1e9),
        "^IXIC": _df(270, 15000, 19000, 2e9),
        "GRACE_TECH": _df(5, 100, 105, 2_000_000),  # too short -> compute_stock_technicals returns None
    }
    for i in range(5):
        prices[f"OK{i}"] = _df(270, 40 + i, 160 + i * 5, 2_000_000)

    monkeypatch.setattr(
        pipeline_mod,
        "download_ohlcv_batches",
        lambda tickers: {t: prices[t] for t in tickers if t in prices},
    )
    monkeypatch.setattr(pipeline_mod, "load_sec_cik_map", lambda session=None: {})
    monkeypatch.setattr(
        pipeline_mod,
        "fetch_company_fundamentals",
        lambda ticker, cik_map, session=None: {
            **pipeline_mod._empty_fundamentals(),
            "sector": "Technology",
        },
    )

    out_json = tmp_path / "latest.json"
    state_json = tmp_path / "state.json"
    state_json.write_text(
        json.dumps(
            {
                "last_run_date": "2026-12-14",
                "active": {
                    "GRACE_DL": {"first_seen": "2026-12-10", "days_on_list": 3, "is_new_today": False},
                    "GRACE_TECH": {"first_seen": "2026-12-11", "days_on_list": 2, "is_new_today": False},
                },
            }
        ),
        encoding="utf-8",
    )

    snap = pipeline_mod.run_pipeline(out_json, state_json)
    assert snap["universe_stats"]["failed_downloads"] == 1
    saved_state = json.loads(state_json.read_text(encoding="utf-8"))
    assert saved_state["active"]["GRACE_DL"] == {
        "first_seen": "2026-12-10",
        "days_on_list": 3,
        "is_new_today": False,
        "grace_days": 1,
    }
    assert "GRACE_TECH" not in saved_state["active"]
    assert "\n" not in out_json.read_text(encoding="utf-8")
    # Confirm no +5 sector bonus appears in pipeline output
    for rec in snap["main_list"]:
        assert rec["oneil_letters"]["L"]["sector_delta"] is None
        assert rec["oneil_letters"]["L"]["pts"] <= 10


def test_main_aborts_on_mass_failure_without_overwriting_files(monkeypatch, tmp_path: Path, capsys):
    universe = [
        {"ticker": f"T{i}", "raw_symbol": f"T{i}", "name": f"T{i}", "exchange": "NASDAQ"}
        for i in range(4)
    ]
    monkeypatch.setattr(pipeline_mod, "fetch_us_common_universe", lambda session=None: universe)
    prices = {
        "^GSPC": _df(270, 5000, 6000, 1e9),
        "^IXIC": _df(270, 15000, 19000, 2e9),
        "T0": _df(270, 40, 160, 2_000_000),
        "T1": _df(270, 40, 160, 2_000_000),
        # T2, T3 failed -> 2/4 = 50% > 20%
    }
    monkeypatch.setattr(
        pipeline_mod,
        "download_ohlcv_batches",
        lambda tickers: {t: prices[t] for t in tickers if t in prices},
    )

    out_json = tmp_path / "latest.json"
    state_json = tmp_path / "state.json"
    out_sentinel = '{"sentinel": "latest"}'
    state_sentinel = '{"sentinel": "state"}'
    out_json.write_text(out_sentinel, encoding="utf-8")
    state_json.write_text(state_sentinel, encoding="utf-8")

    rc = pipeline_mod.main(["--out", str(out_json), "--state", str(state_json)])
    captured = capsys.readouterr()
    assert rc == 1
    assert "ERROR:" in captured.err
    assert out_json.read_text(encoding="utf-8") == out_sentinel
    assert state_json.read_text(encoding="utf-8") == state_sentinel


def test_main_aborts_on_missing_benchmark_without_overwriting_files(monkeypatch, tmp_path: Path, capsys):
    universe = [{"ticker": "T0", "raw_symbol": "T0", "name": "T0", "exchange": "NASDAQ"}]
    monkeypatch.setattr(pipeline_mod, "fetch_us_common_universe", lambda session=None: universe)
    prices = {
        "^GSPC": _df(270, 5000, 6000, 1e9),
        # ^IXIC missing
        "T0": _df(270, 40, 160, 2_000_000),
    }
    monkeypatch.setattr(
        pipeline_mod,
        "download_ohlcv_batches",
        lambda tickers: {t: prices[t] for t in tickers if t in prices},
    )

    out_json = tmp_path / "latest.json"
    state_json = tmp_path / "state.json"
    out_sentinel = '{"sentinel": "latest"}'
    state_sentinel = '{"sentinel": "state"}'
    out_json.write_text(out_sentinel, encoding="utf-8")
    state_json.write_text(state_sentinel, encoding="utf-8")

    rc = pipeline_mod.main(["--out", str(out_json), "--state", str(state_json)])
    captured = capsys.readouterr()
    assert rc == 1
    assert "^IXIC" in captured.err
    assert out_json.read_text(encoding="utf-8") == out_sentinel
    assert state_json.read_text(encoding="utf-8") == state_sentinel


def test_state_not_saved_when_output_replace_fails(monkeypatch, tmp_path: Path):
    import pytest

    universe = [{"ticker": "WIN", "raw_symbol": "WIN", "name": "Win Corp", "exchange": "NASDAQ"}]
    monkeypatch.setattr(pipeline_mod, "fetch_us_common_universe", lambda session=None: universe)
    prices = {
        "^GSPC": _df(270, 5000, 6000, 1e9),
        "^IXIC": _df(270, 15000, 19000, 2e9),
        "WIN": _df(270, 40, 160, 2_000_000),
    }
    monkeypatch.setattr(pipeline_mod, "download_ohlcv_batches", lambda tickers: {t: prices[t] for t in tickers if t in prices})
    monkeypatch.setattr(pipeline_mod, "load_sec_cik_map", lambda session=None: {})
    monkeypatch.setattr(pipeline_mod, "fetch_company_fundamentals", lambda ticker, cik_map, session=None: pipeline_mod._empty_fundamentals())

    out_json = tmp_path / "latest.json"
    state_json = tmp_path / "state.json"
    state_sentinel = '{"sentinel": "state"}'
    state_json.write_text(state_sentinel, encoding="utf-8")

    orig_replace = Path.replace

    def fail_latest_replace(self: Path, target: Path):
        if Path(target) == out_json:
            raise OSError("disk full")
        return orig_replace(self, target)

    monkeypatch.setattr(Path, "replace", fail_latest_replace)
    with pytest.raises(OSError, match="disk full"):
        pipeline_mod.run_pipeline(out_json, state_json)

    assert state_json.read_text(encoding="utf-8") == state_sentinel



