# US Growth Stock Screener (Phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and deploy Phase 1 of the daily US growth stock screener (Minervini SEPA + O'Neil CAN SLIM) with a 2-stage Python pipeline, GitHub Actions daily workflow, and mobile-first dark GitHub Pages UI.

**Architecture:** Modular Python package (`screener/`) orchestrated by `pipeline.py` running Stage 0 (NASDAQ Trader symbol universe), Stage 1 (`yfinance` batch OHLCV + Minervini 8-rule Trend Template + IBD-style `RS (est.)`), Market Direction ("M") dual analyzer, Stage 2 (SEC EDGAR XBRL + `yfinance` fundamentals only for `8/8` and `7/8` candidates), dual SEPA/CAN SLIM scoring & contradiction labeling, daily `days_on_list` state tracking, and `build_ui.py` emitting a 100% self-contained single-file mobile web app (`site/index.html`) deployed to GitHub Pages.

**Tech Stack:** Python 3.12, `yfinance`, `pandas`, `numpy`, `requests`, `pytest`, vanilla HTML/CSS/JS (zero external JS/CDN runtime dependencies), GitHub Actions + GitHub Pages.

**Spec:** `docs/superpowers/specs/2026-12-15-us-growth-screener-design.md`

---

## Global Constraints

- Python 3.12+, zero paid API keys, zero external CDN `<script>` tags in `site/index.html`.
- Tier 1 public market data only (zero PII, secrets, or account data in repo or HTML).
- Anti-Hallucination Gate: every numeric metric records `source` and `period`/`as_of`; missing values stay `None` in JSON and render as `—` or `[UNVERIFIED]` in UI—never fabricated or defaulted to `0`.
- Exact copy rules: RS is always labelled `RS (est.)`; qualitative CAN SLIM `N` catalyst is labelled `Manual check`; institutional ownership is labelled `Inst. % (snapshot)`; footer includes `"Screening tool only — not investment advice"`.
- Mobile HTML standard (`uiuxpromax` Financial Dashboard Dark + Dashboard Data + Mobile UX): 390px zero horizontal overflow, `viewport-fit=cover`, `env(safe-area-inset-*)`, `overscroll-behavior: contain`, `>= 44x44px` touch targets, `>= 8px` gaps, inline SVG icons only (no emoji UI icons), dark palette (`#020617`, `#0E1223`, `#1A1E2F`, `#334155`, `#F8FAFC`, `#94A3B8`, `#22C55E`, `#EF4444`, `#38BDF8`, `#F59E0B`, `#F97316`), `tabular-nums`.

## Review Focus

1. **SEC EDGAR 10-K missing standalone Q4 & mixed 9M YTD durations:** `screener/fundamentals.py` filters standalone quarters (`70 <= days <= 110`) and derives Q4 from `FY_10K - YTD_9M` (or `FY_10K - (Q1+Q2+Q3)`) without confusing 6M/9M cumulative values with single quarters (pinned in Task 4).
2. **Negative/near-zero prior-year EPS & negative Stockholders' Equity:** `screener/fundamentals.py` handles turnarounds (`prev < 0, curr > 0` via `(curr - prev) / abs(prev)` with `turnaround=True`), returns `None` when `abs(prev) < 0.01`, and returns `None` for ROE when `equity <= 0` (pinned in Task 4).
3. **Ticker normalization & non-common securities leaking in:** `screener/universe.py` converts NYSE class dots (`BRK.B` -> `BRK-B`), drops ETFs, test issues, preferreds (`$`), warrants/units/rights (`W`/`U`/`R` suffixes & name keywords), and `File Creation Time:` trailer lines (pinned in Task 1).
4. **Zero-survivor bear market or partial network failures:** `screener/pipeline.py`, `scoring.py`, and `build_ui.py` gracefully handle empty `main_list: []` and per-ticker fetch failures without crashing or fabricating numbers, rendering a clear empty-state card in the mobile UI (pinned in Tasks 5, 7, 8).
5. **Same-day manual re-runs inflating `days_on_list`:** `screener/state.py` is idempotent on identical `as_of_date`, preserving `is_new_today` and not double-incrementing `days_on_list` (pinned in Task 6).

---

### Task 1: Project Scaffolding & Universe Parser

**Files:**
- Create: `requirements.txt`
- Create: `screener/__init__.py`
- Create: `screener/universe.py`
- Test: `tests/test_universe.py`

**Interfaces:**
- Consumes: Raw pipe-delimited text from NASDAQ Trader (`nasdaqlisted.txt`, `otherlisted.txt`) or `requests.Session`.
- Produces:
  - `normalize_yahoo_ticker(symbol: str) -> str`
  - `parse_nasdaq_listed(text: str) -> list[dict]`
  - `parse_other_listed(text: str) -> list[dict]`
  - `fetch_us_common_universe(session: Any | None = None) -> list[dict]` returning `[{"ticker": str, "raw_symbol": str, "name": str, "exchange": str}]`

- [ ] **Step 1: Create `requirements.txt`, `screener/__init__.py`, and write the failing test**

Add `yfinance>=0.2.50`, `pandas>=2.2.0`, `numpy>=1.26.0`, `requests>=2.32.0`, `pytest>=8.0.0`, `pyyaml>=6.0` to `requirements.txt`, create empty `screener/__init__.py`, and write `tests/test_universe.py`:

```python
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
    assert [x["ticker"] for x in nasdaq] == ["NVDA"]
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
    assert [x["ticker"] for x in universe] == ["NVDA", "BRK-B", "PLTR"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_universe.py -v`
Expected: FAIL with `ModuleNotFoundError` or `ImportError`

- [ ] **Step 3: Implement `screener/universe.py`**

Implement `normalize_yahoo_ticker`, `parse_nasdaq_listed`, `parse_other_listed`, and `fetch_us_common_universe` fetching `https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt` and `https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt`:
- Skip empty lines and `File Creation Time:` trailer lines.
- Drop rows where `ETF == "Y"` or `Test Issue == "Y"` or `NextShares == "Y"`.
- In `otherlisted.txt`, keep only exchanges `N` (`NYSE`), `A` (`NYSE American`), or `Z`/`P` excluded unless needed—specifically `N` and `A` per spec.
- Drop preferred/special symbols containing `$`, `^`, `/`, or space, and drop warrants/units/rights/notes via symbol suffix (`W`, `U`, `R` on >=5-char NASDAQ tickers or security name markers `warrant`, `unit`, `rights`, `preferred`, `depositary`, `notes`, `subordinated`, `acquisition corp`, unless explicitly common stock). Keep ADRs (`American Depositary Shares`) when `ETF == "N"` and not preferred/warrant/unit/right.
- Normalize `.` → `-` via `normalize_yahoo_ticker` and deduplicate preserving order.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_universe.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add requirements.txt screener/__init__.py screener/universe.py tests/test_universe.py
git commit -m "feat: add US common stock universe parser and ticker normalization"
```

---

### Task 2: Technicals, Liquidity Filter, `RS (est.)` & Minervini 8-Point Trend Template

**Files:**
- Create: `screener/technicals.py`
- Test: `tests/test_technicals.py`

**Interfaces:**
- Consumes: Ticker string and daily OHLCV `pd.DataFrame` (`Open`, `High`, `Low`, `Close`, `Volume`, DatetimeIndex).
- Produces:
  - `compute_stock_technicals(ticker: str, df: pd.DataFrame) -> dict | None`
  - `assign_rs_percentiles(records: list[dict]) -> list[dict]`
  - `evaluate_trend_template(rec: dict) -> dict` returning `{"passed_count": int, "passed_all": bool, "rules": list[dict], "failed_rules": list[str], "meets_2013_low_30pct": bool, "within_15pct_high": bool}`

- [ ] **Step 1: Write the failing test**

Create `tests/test_technicals.py`:

```python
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
    for i, (t, s, e) in enumerate([("LAG", 100.0, 90.0), ("MID", 80.0, 110.0), ("LEAD", 40.0, 140.0)]):
        r = compute_stock_technicals(t, _make_uptrend_df(280, s, e, 2_000_000))
        assert r is not None
        recs.append(r)
    ranked = {r["ticker"]: r for r in assign_rs_percentiles(recs)}
    assert ranked["LEAD"]["rs_est"] == 99
    assert ranked["LAG"]["rs_est"] == 1
    assert ranked["MID"]["rs_est"] > ranked["LAG"]["rs_est"]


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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_technicals.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `screener/technicals.py`**

- In `compute_stock_technicals(ticker, df)`:
  - Drop NaNs in `Close`/`Volume`; reject if `len < 220`, latest `close <= 10.0`, or 50-day avg dollar volume (`mean(Close[-50:] * Volume[-50:])`) `<= 20_000_000`.
  - Compute `sma50`, `sma150`, `sma200`, `sma200_1m_up` (`sma200[-1] > sma200[-22]`), `sma200_4m_up` (True if `len >= 285` and `sma200[-1] > sma200[-85]`, else False/None).
  - Compute 52-week (`[-252:]` or available) `low_52w`, `high_52w`, `pct_above_52w_low`, `pct_from_52w_high`, `is_new_52w_high`, `is_new_52w_low`.
  - Compute IBD-style weighted `raw_rs = 0.40 * R_63 + 0.20 * R_126 + 0.20 * R_189 + 0.20 * R_252` (using earliest close if `< 252` days, never below 220 days).
  - Compute `up_down_vol_ratio_50d` (sum volume on up closes vs down closes over last 50 days, capped/rounded cleanly), `atr_contraction_ratio` (`ATR10 / ATR50`), and `vol_dryup_ratio` (`mean(Vol[-10:]) / mean(Vol[-50:])`).
  - Tag `source="Yahoo Finance"` and `as_of_date` as `YYYY-MM-DD`.
- In `assign_rs_percentiles(records)`: rank `raw_rs` from `1` to `99` across `records` (handle `len == 1` → `99` or edge gracefully, multiple items linearly scaled `1 + round(98 * rank_idx / (n - 1))`).
- In `evaluate_trend_template(rec)`: test all 8 rules from the spec verbatim (`rs_est >= 80` for Rule 8), returning rule list, `passed_count`, `passed_all`, `failed_rules`, `meets_2013_low_30pct` (`>= 30%`), and `within_15pct_high` (`<= 15%`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_technicals.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add screener/technicals.py tests/test_technicals.py
git commit -m "feat: add technicals, liquidity filter, RS (est.), and Trend Template"
```

---

### Task 3: Dual Market Direction ("M") Analyzer

**Files:**
- Create: `screener/market.py`
- Test: `tests/test_market.py`

**Interfaces:**
- Consumes: Daily OHLCV DataFrames for `^GSPC` (S&P 500) and `^IXIC` (Nasdaq Composite), plus `breadth = {"pct_stage2": float, "net_new_highs": int, "liquid_count": int, "stage2_count": int}`.
- Produces:
  - `count_distribution_days(df: pd.DataFrame, window: int = 25) -> dict`
  - `detect_follow_through_day(df: pd.DataFrame) -> dict`
  - `analyze_market_direction(spx_df: pd.DataFrame, ixic_df: pd.DataFrame, breadth: dict) -> dict`

- [ ] **Step 1: Write the failing test**

Create `tests/test_market.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_market.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `screener/market.py`**

- `count_distribution_days`: inspect the trailing `window` (25) sessions. A session is a distribution day if `(Close[t] / Close[t-1] - 1) <= -0.002` and `Volume[t] > Volume[t-1]`. Expire any distribution day if any subsequent session in the window closes `>= Close[t] * 1.05`.
- `detect_follow_through_day`: find lowest close in last 20 sessions; starting from first up/hold rebound day as Day 1, flag `has_ftd = True` if on Day `>= 4` (before breaking the rally low) a session closes `>= +1.25%` on `Volume[t] > Volume[t-1]`.
- `analyze_market_direction`:
  - O'Neil status: max distribution count across `^GSPC` and `^IXIC` + index position relative to 50d/200d SMAs (`>= 5` dist days & index below 50d SMA or `>= 6` dist days without active FTD -> `Market in Correction`; `3–4` dist days or below 50d SMA with `<= 4` -> `Uptrend Under Pressure`; else `Confirmed Uptrend`).
  - Minervini status: uses index vs 50/150/200 SMAs + `pct_stage2` and `net_new_highs` (`Risk-On` if indices above 50/200 SMAs and `pct_stage2 >= 10%` & `net_new_highs >= 0`; `Defensive` if both indices below 200d SMA or `pct_stage2 < 4%`; else `Selective`).
  - `is_split`: True whenever O'Neil and Minervini lean oppositely (e.g., O'Neil `Uptrend Under Pressure`/`Market in Correction` while Minervini `Risk-On`, OR O'Neil `Confirmed Uptrend` while Minervini `Defensive`). Generate concise `split_reason`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_market.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add screener/market.py tests/test_market.py
git commit -m "feat: add dual O'Neil/Minervini market direction and split analyzer"
```

---

### Task 4: SEC EDGAR XBRL & `yfinance` Fundamentals

**Files:**
- Create: `screener/fundamentals.py`
- Test: `tests/test_fundamentals.py`

**Interfaces:**
- Consumes: SEC EDGAR `companyfacts` JSON dict (`us-gaap`), `yfinance` `info` dict, optional `yf_quarterly` DataFrame, `cik_map`.
- Produces:
  - `compute_yoy_growth(curr: float | None, prev: float | None) -> tuple[float | None, bool]`
  - `extract_sec_fundamentals(companyfacts: dict) -> dict`
  - `merge_yfinance_supplement(sec_data: dict | None, yf_info: dict, yf_quarterly: Any | None = None) -> dict`
  - `load_sec_cik_map(session: Any | None = None) -> dict[str, str]`
  - `fetch_company_fundamentals(ticker: str, cik_map: dict[str, str], session: Any | None = None, yf_ticker_obj: Any | None = None) -> dict`

- [ ] **Step 1: Write the failing test (including Review Focus #1 and #2)**

Create `tests/test_fundamentals.py`:

```python
from screener.fundamentals import (
    compute_yoy_growth,
    extract_sec_fundamentals,
    merge_yfinance_supplement,
)


def _fact(start, end, val, form="10-Q", fy=2026):
    return {"start": start, "end": end, "val": val, "form": form, "fy": fy}


def test_derives_q4_and_ignores_9m_ytd():
    # Review Focus #1: 9M YTD + 10-K FY present, no standalone Q4; must derive Q4 and ignore 9M as a quarter
    facts = {
        "facts": {
            "us-gaap": {
                "EarningsPerShareDiluted": {
                    "units": {
                        "USD/shares": [
                            _fact("2024-01-01", "2024-03-31", 0.50),
                            _fact("2024-04-01", "2024-06-30", 0.60),
                            _fact("2024-07-01", "2024-09-30", 0.70),
                            _fact("2024-01-01", "2024-09-30", 1.80),  # 9M YTD (must NOT be treated as a quarter)
                            _fact("2024-01-01", "2024-12-31", 2.60, "10-K"),  # Q4 derived = 0.80
                            _fact("2025-01-01", "2025-03-31", 0.55),  # +10%
                            _fact("2025-04-01", "2025-06-30", 0.72),  # +20%
                            _fact("2025-07-01", "2025-09-30", 0.98),  # +40%
                            _fact("2025-01-01", "2025-09-30", 2.25),
                            _fact("2025-01-01", "2025-12-31", 3.55, "10-K"),  # Q4 derived = 1.30 -> +62.5%
                        ]
                    }
                },
                "Revenues": {
                    "units": {
                        "USD": [
                            _fact("2024-01-01", "2024-03-31", 100),
                            _fact("2024-04-01", "2024-06-30", 100),
                            _fact("2024-07-01", "2024-09-30", 100),
                            _fact("2024-01-01", "2024-09-30", 300),
                            _fact("2024-01-01", "2024-12-31", 400, "10-K"),
                            _fact("2025-01-01", "2025-03-31", 108),   # +8%
                            _fact("2025-04-01", "2025-06-30", 118),   # +18%
                            _fact("2025-07-01", "2025-09-30", 132),   # +32%
                            _fact("2025-01-01", "2025-09-30", 358),
                            _fact("2025-01-01", "2025-12-31", 508, "10-K"),  # Q4=150 -> +50%
                        ]
                    }
                },
                "NetIncomeLoss": {
                    "units": {
                        "USD": [
                            _fact("2025-04-01", "2025-06-30", 11.8),   # 10%
                            _fact("2025-07-01", "2025-09-30", 15.84),  # 12%
                            _fact("2025-01-01", "2025-09-30", 35.0),
                            _fact("2025-01-01", "2025-12-31", 57.5, "10-K"),  # Q4=22.5 -> 15%
                        ]
                    }
                },
                "StockholdersEquity": {
                    "units": {"USD": [{"end": "2025-12-31", "val": 250.0, "form": "10-K"}]}
                },
            }
        }
    }
    out = extract_sec_fundamentals(facts)
    assert out["quarters"][0]["period_end"] == "2025-12-31"
    assert round(out["quarters"][0]["eps"], 2) == 1.30
    assert out["code_33"] is True
    assert round(out["roe_pct"], 1) == 23.0


def test_steady_growth_is_not_code_33():
    facts = {
        "facts": {
            "us-gaap": {
                "EarningsPerShareDiluted": {
                    "units": {
                        "USD/shares": [
                            _fact("2024-01-01", "2024-03-31", 1.00),
                            _fact("2024-04-01", "2024-06-30", 1.00),
                            _fact("2024-07-01", "2024-09-30", 1.00),
                            _fact("2025-01-01", "2025-03-31", 1.30),
                            _fact("2025-04-01", "2025-06-30", 1.30),
                            _fact("2025-07-01", "2025-09-30", 1.30),
                        ]
                    }
                }
            }
        }
    }
    out = extract_sec_fundamentals(facts)
    assert out["code_33"] is False


def test_negative_prior_eps_and_negative_equity():
    # Review Focus #2: turnaround, near-zero denom, negative equity ROE -> None
    pct, turn = compute_yoy_growth(0.40, -0.20)
    assert turn is True and round(pct, 1) == 300.0
    pct_zero, _ = compute_yoy_growth(0.10, 0.002)
    assert pct_zero is None

    facts = {
        "facts": {
            "us-gaap": {
                "NetIncomeLoss": {"units": {"USD": [_fact("2025-01-01", "2025-12-31", 50.0, "10-K")]}},
                "StockholdersEquity": {"units": {"USD": [{"end": "2025-12-31", "val": -100.0, "form": "10-K"}]}},
            }
        }
    }
    out = extract_sec_fundamentals(facts)
    assert out["roe_pct"] is None


def test_merge_yfinance_adr_fallback():
    merged = merge_yfinance_supplement(
        None,
        {"sector": "Technology", "industry": "Semiconductors", "heldPercentInstitutions": 0.68, "marketCap": 5e10, "floatShares": 4e8},
    )
    assert merged["sector"] == "Technology"
    assert round(merged["inst_ownership_pct"], 1) == 68.0
    assert merged["quarters"] == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_fundamentals.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `screener/fundamentals.py`**

- Use SEC-compliant `User-Agent` (`USGrowthScreener/1.0 (personal-research@github.com)`) and polite `0.13s` delay between EDGAR calls.
- Implement tag fallback priority lists:
  - EPS: `["EarningsPerShareDiluted", "EarningsPerShareBasic"]`
  - Revenue: `["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"]`
  - NetIncome: `["NetIncomeLoss", "ProfitLoss"]`
  - Equity: `["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]`
- Duration bucketing: standalone quarter if `70 <= (end - start).days <= 110`; 9M YTD if `250 <= days <= 290`; annual if `345 <= days <= 385` (preferring `10-K`). Derive Q4 whenever an annual FY period has an end date matching no standalone quarter by subtracting matching-FY `YTD_9M` (or sum of matching-FY Q1+Q2+Q3 if all 3 exist). Deduplicate by `end` date keeping latest filed/10-K entry.
- Compute YoY growth matching each quarter to prior-year period within `350 <= gap_days <= 380` via `compute_yoy_growth`.
- Check Code 33: `len(quarters) >= 3` where YoY EPS growth strictly increases across the last 3 quarters (`g[0] > g[1] > g[2]`), YoY Revenue growth strictly increases across the last 3 quarters, and `net_margin_pct` strictly expands across the last 3 quarters.
- Extract 3-year annual EPS CAGR & consistency (positive YoY EPS growth in each of last 2–3 annual transitions) and ROE (`100 * TTM Net Income / latest Stockholders' Equity`, `None` if `equity <= 0`).
- `merge_yfinance_supplement` merges `sector`, `industry`, `market_cap`, `float_shares`, `inst_ownership_pct` (`heldPercentInstitutions * 100`), `days_to_earnings` (from `earningsTimestamp`/`earningsTimestampStart` in `yf_info`), and uses `yf_quarterly` income statement as fallback if SEC returned empty quarters (`source="Yahoo Finance"`). Missing numbers remain `None`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_fundamentals.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add screener/fundamentals.py tests/test_fundamentals.py
git commit -m "feat: add SEC EDGAR XBRL and yfinance fundamentals extractor"
```

---

### Task 5: Dual Minervini SEPA & O'Neil CAN SLIM Scoring + Contradiction Engine

**Files:**
- Create: `screener/scoring.py`
- Test: `tests/test_scoring.py`

**Interfaces:**
- Consumes: `tech` dict (Task 2), `tt` dict (Task 2), `fund` dict (Task 4), optional `sector_rs_delta`.
- Produces:
  - `score_minervini_sepa(tech: dict, tt: dict, fund: dict) -> dict` (`score`, `code_33`, `breakdown`)
  - `score_oneil_canslim(tech: dict, tt: dict, fund: dict, sector_rs_delta: float | None = None) -> dict` (`score`, `letters`)
  - `classify_stock_recommendation(minervini: dict, oneil: dict, fund: dict) -> dict` (`badge`, `is_split`, `split_reason`, `earnings_warning_days`)

- [ ] **Step 1: Write the failing test (includes Review Focus #4 missing-fundamentals edge case)**

Create `tests/test_scoring.py`:

```python
from screener.scoring import (
    score_minervini_sepa,
    score_oneil_canslim,
    classify_stock_recommendation,
)


def _base_tech(rs=94, mcap=15e9):
    return {
        "ticker": "TEST",
        "close": 120.0,
        "rs_est": rs,
        "pct_from_52w_high": 4.0,
        "pct_above_52w_low": 95.0,
        "sma200_4m_up": True,
        "up_down_vol_ratio_50d": 1.6,
        "atr_contraction_ratio": 0.65,
        "vol_dryup_ratio": 0.70,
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_scoring.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `screener/scoring.py`**

Implement exact point buckets from the spec:
- `score_minervini_sepa`: Trend & RS velocity (35 pts: RS 80–99 + 4m SMA200 uptrend + proximity to 52w high), Recent Fundamentals & Code 33 (40 pts: Q EPS >= 25%/50%, Q Sales >= 20%, EPS/Sales/Margin 3Q acceleration & full Code 33 bonus), Supply/Tightness/Nimble Cap (25 pts: 50d Up/Down volume >= 1.2/1.5, ATR contraction <= 0.85 + volume dry-up <= 0.85, nimble cap <$50B). Never penalize missing 3-year annual history.
- `score_oneil_canslim`: `C` (25), `A` (25: 3yr CAGR >= 25% + consistency + ROE >= 17%), `N` (10: proximity to 52w high + `"manual_check": "Manual check"`), `S` (15: Up/Down vol + smaller float bonus), `L` (15: RS >= 80/90 + positive `sector_rs_delta`), `I` (10: `inst_ownership_pct` in `20..85%` + `"label": "Inst. % (snapshot)"`).
- `classify_stock_recommendation`: Apply exact badge rules (`Both Recommend`, `Minervini Pick`, `O'Neil Pick`, `Stage 2 Only`), `is_split` when `|m - o| >= 15` or core divergence (e.g., Code 33 pass vs `A` fail, or `A` pass vs recent Q slowdown), concise `split_reason`, and `earnings_warning_days` if `days_to_earnings is not None and 0 <= days_to_earnings <= 14`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_scoring.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add screener/scoring.py tests/test_scoring.py
git commit -m "feat: add dual Minervini/O'Neil scoring and contradiction engine"
```

---

### Task 6: Daily State & `New Today` / `Days on List` Tracker

**Files:**
- Create: `screener/state.py`
- Test: `tests/test_state.py`

**Interfaces:**
- Consumes: Persistent JSON state file path (`data/state.json`), today's ticker list, `as_of_date` (`YYYY-MM-DD`).
- Produces:
  - `load_state(path: Path) -> dict`
  - `save_state(path: Path, state: dict) -> None`
  - `update_list_state(prev_state: dict, today_tickers: list[str], as_of_date: str) -> tuple[dict, dict[str, dict]]`

- [ ] **Step 1: Write the failing test (including Review Focus #5 idempotency)**

Create `tests/test_state.py`:

```python
from pathlib import Path
from screener.state import load_state, save_state, update_list_state


def test_new_returning_and_dropped_streaks():
    s0 = {}
    s1, meta1 = update_list_state(s0, ["NVDA", "PLTR"], "2026-12-14")
    assert meta1["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 1, "is_new_today": True}

    s2, meta2 = update_list_state(s1, ["NVDA", "CRWD"], "2026-12-15")
    assert meta2["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 2, "is_new_today": False}
    assert meta2["CRWD"] == {"first_seen": "2026-12-15", "days_on_list": 1, "is_new_today": True}
    assert "PLTR" not in s2["active"]

    # PLTR re-enters later -> streak resets to 1
    s3, meta3 = update_list_state(s2, ["NVDA", "PLTR"], "2026-12-16")
    assert meta3["PLTR"]["days_on_list"] == 1
    assert meta3["PLTR"]["is_new_today"] is True


def test_same_day_rerun_is_idempotent(tmp_path: Path):
    # Review Focus #5: re-running same as_of_date must NOT double increment days_on_list
    s1, meta1 = update_list_state({}, ["NVDA"], "2026-12-14")
    s2, meta2 = update_list_state(s1, ["NVDA", "MSFT"], "2026-12-15")
    assert meta2["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 2, "is_new_today": False}
    assert meta2["MSFT"] == {"first_seen": "2026-12-15", "days_on_list": 1, "is_new_today": True}

    s2_rerun, meta2_rerun = update_list_state(s2, ["NVDA", "MSFT"], "2026-12-15")
    assert meta2_rerun["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 2, "is_new_today": False}
    assert meta2_rerun["MSFT"] == {"first_seen": "2026-12-15", "days_on_list": 1, "is_new_today": True}

    p = tmp_path / "state.json"
    save_state(p, s2_rerun)
    assert load_state(p)["last_run_date"] == "2026-12-15"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_state.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `screener/state.py`**

Store `{"last_run_date": str, "active": {ticker: {"first_seen": str, "days_on_list": int, "is_new_today": bool}}}`. When `prev_state.get("last_run_date") == as_of_date`, reuse existing entries verbatim for returning tickers and set `days_on_list=1, is_new_today=True` for any newly added ticker. When advancing to a new `as_of_date`, increment `days_on_list` by `1` and set `is_new_today=False` for tickers present in `prev_state["active"]`, dropping absent tickers. `load_state` returns `{}` if missing.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_state.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add screener/state.py tests/test_state.py
git commit -m "feat: add idempotent daily state and days-on-list tracker"
```

---

### Task 7: End-to-End 2-Stage Pipeline Orchestrator

**Files:**
- Create: `screener/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `universe`, `technicals`, `market`, `fundamentals`, `scoring`, `state`.
- Produces:
  - `run_pipeline(output_json: Path, state_path: Path, limit: int | None = None, smoke: bool = False) -> dict`
  - CLI: `python -m screener.pipeline --out data/latest.json --state data/state.json [--limit N] [--smoke]`

- [ ] **Step 1: Write the failing test (2-stage gating + Review Focus #4 empty/failure resilience)**

Create `tests/test_pipeline.py`:

```python
import json
from pathlib import Path
import numpy as np
import pandas as pd
import screener.pipeline as pipeline_mod


def _df(days=270, start=40.0, end=140.0, vol=2_000_000):
    dates = pd.bdate_range("2025-11-01", periods=days)
    c = np.linspace(start, end, days)
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": np.full(days, vol)}, index=dates)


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
    monkeypatch.setattr(pipeline_mod, "download_ohlcv_batches", lambda tickers: {t: prices[t] for t in tickers if t in prices})
    monkeypatch.setattr(pipeline_mod, "load_sec_cik_map", lambda session=None: {"WIN": "0000000001"})

    fetched_stage2 = []
    def fake_fetch_fund(ticker, cik_map, session=None):
        fetched_stage2.append(ticker)
        if ticker == "FAIL":
            raise RuntimeError("transient network error")
        return {
            "quarters": [], "annual_eps": [], "code_33": False,
            "eps_accelerating_3q": False, "sales_accelerating_3q": False, "margin_expanding_3q": False,
            "latest_q_eps_yoy": 40.0, "latest_q_sales_yoy": 30.0,
            "annual_eps_3yr_cagr": 32.0, "annual_eps_consistent_3yr": True, "roe_pct": 22.0,
            "sector": "Tech", "industry": "Software", "market_cap": 10e9,
            "float_shares": 8e7, "inst_ownership_pct": 55.0, "days_to_earnings": 30,
            "fundamental_source": "SEC EDGAR", "as_of_period": "2025-12-31",
        }
    monkeypatch.setattr(pipeline_mod, "fetch_company_fundamentals", fake_fetch_fund)

    out_json = tmp_path / "latest.json"
    state_json = tmp_path / "state.json"
    snap = pipeline_mod.run_pipeline(out_json, state_json)
    assert "LAG" not in fetched_stage2
    assert len(snap["main_list"]) >= 1
    assert json.loads(out_json.read_text())["disclaimer"] == "Screening tool only — not investment advice"


def test_empty_survivors_bear_market_writes_valid_json(monkeypatch, tmp_path: Path):
    # Review Focus #4: 0 stocks pass Trend Template -> valid empty lists
    monkeypatch.setattr(pipeline_mod, "fetch_us_common_universe", lambda session=None: [{"ticker": "LAG", "raw_symbol": "LAG", "name": "Lag", "exchange": "NYSE"}])
    prices = {"^GSPC": _df(270, 6000, 4800, 1e9), "^IXIC": _df(270, 19000, 15000, 2e9), "LAG": _df(270, 150, 90, 2_000_000)}
    monkeypatch.setattr(pipeline_mod, "download_ohlcv_batches", lambda tickers: prices)
    monkeypatch.setattr(pipeline_mod, "load_sec_cik_map", lambda session=None: {})

    snap = pipeline_mod.run_pipeline(tmp_path / "latest.json", tmp_path / "state.json")
    assert snap["main_list"] == []
    assert snap["near_miss_watch"] == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_pipeline.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `screener/pipeline.py`**

- Implement `download_ohlcv_batches(tickers: list[str], period: str = "400d", chunk_size: int = 100) -> dict[str, pd.DataFrame]` using `yfinance.download(..., group_by="ticker", threads=True, progress=False)` with retry/exception guard per chunk.
- In `run_pipeline`:
  1. Fetch universe (`--smoke` slices to a curated liquid seed list + first N tickers, `--limit` caps tickers).
  2. Download `^GSPC`, `^IXIC`, and universe OHLCV.
  3. Compute `compute_stock_technicals` across all tickers, run `assign_rs_percentiles`, run `evaluate_trend_template` on every liquid stock, compute `breadth` (`pct_stage2`, `net_new_highs`).
  4. Partition into `8/8` (`main_candidates`) and `7/8` (`near_miss_candidates`), and fetch Stage 2 SEC EDGAR + `yfinance` fundamentals **only** for those candidates (catching per-ticker errors cleanly so one bad ticker never crashes the run, falling back to `None` fundamentals).
  5. Compute sector median RS to supply `sector_rs_delta` for CAN SLIM `L`.
  6. Score every candidate (`score_minervini_sepa`, `score_oneil_canslim`, `classify_stock_recommendation`), update `state.py` for `main_candidates` (`days_on_list`, `is_new_today`), sort `main_list` by `max(minervini_score, oneil_score)` then `rs_est` descending.
  7. Write atomic JSON to `output_json` including `generated_at_utc`, `generated_at_hkt`, `as_of_date`, `universe_stats`, `market`, `main_list`, `near_miss_watch`, and `disclaimer: "Screening tool only — not investment advice"`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_pipeline.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add screener/pipeline.py tests/test_pipeline.py
git commit -m "feat: add 2-stage screening pipeline orchestrator and CLI"
```

---

### Task 8: `uiuxpromax` Mobile-First HTML Builder & GitHub Actions Daily Workflow

**Files:**
- Create: `screener/build_ui.py`
- Create: `.github/workflows/daily_screen.yml`
- Test: `tests/test_build_ui.py`

**Interfaces:**
- Consumes: `data/latest.json` snapshot produced by Task 7 (`pipeline.py`).
- Produces:
  - `render_html(snapshot: dict) -> str`
  - `build_site(input_json: Path, output_html: Path) -> None`
  - CLI: `python -m screener.build_ui --in data/latest.json --out site/index.html`
  - `.github/workflows/daily_screen.yml`

- [ ] **Step 1: Write the failing test**

Create `tests/test_build_ui.py`:

```python
from pathlib import Path
import yaml
from screener.build_ui import render_html, build_site


def _sample_snapshot(empty=False):
    stock = {
        "ticker": "NVDA",
        "name": "NVIDIA</script> Corp",
        "exchange": "NASDAQ",
        "sector": "Technology",
        "industry": "Semiconductors",
        "close": 142.30,
        "daily_change_pct": 2.41,
        "rs_est": 94,
        "minervini_score": 92,
        "oneil_score": 89,
        "badge": "Both Recommend",
        "code_33": True,
        "is_split": False,
        "split_reason": None,
        "earnings_warning_days": None,
        "is_new_today": True,
        "days_on_list": 1,
        "trend_template": {"passed_count": 8, "passed_all": True, "rules": [{"id": "R1", "label": "Price > SMA150 & SMA200", "passed": True, "detail": "$142.30"}], "failed_rules": []},
        "minervini_breakdown": [],
        "oneil_letters": {"N": {"pts": 10, "max": 10, "manual_check": "Manual check"}, "I": {"pts": 10, "max": 10, "label": "Inst. % (snapshot)", "value": 65.0}},
        "fundamentals": {"quarters": [], "fundamental_source": "SEC EDGAR", "as_of_period": "2026-09-30", "roe_pct": 35.0, "inst_ownership_pct": 65.0},
    }
    return {
        "generated_at_utc": "2026-12-15T22:30:00Z",
        "generated_at_hkt": "2026-12-16 06:30 HKT",
        "as_of_date": "2026-12-15",
        "universe_stats": {"scanned": 1620, "passed_stage2": 1 if not empty else 0, "near_miss": 0},
        "market": {"oneil_status": "Confirmed Uptrend", "minervini_status": "Risk-On", "is_split": False, "split_reason": None, "spx": {"dist_days": 2}, "ixic": {"dist_days": 1}, "breadth": {"pct_stage2": 14.2}},
        "main_list": [] if empty else [stock],
        "near_miss_watch": [],
        "disclaimer": "Screening tool only — not investment advice",
    }


def test_html_self_contained_tokens_and_xss_safe(tmp_path: Path):
    html = render_html(_sample_snapshot(empty=False))
    assert "<script src=" not in html
    assert "</script> Corp" not in html  # escaped cleanly in embedded JSON
    assert "viewport-fit=cover" in html
    assert "#020617" in html and "#0E1223" in html and "#22C55E" in html
    assert "RS (est.)" in html
    assert "Manual check" in html
    assert "Inst. % (snapshot)" in html
    assert "Screening tool only — not investment advice" in html

    out_html = tmp_path / "index.html"
    in_json = tmp_path / "latest.json"
    import json
    in_json.write_text(json.dumps(_sample_snapshot(empty=True)))
    build_site(in_json, out_html)
    empty_html = out_html.read_text()
    assert "0 stocks pass all 8" in empty_html or "No stocks pass" in empty_html


def test_github_workflow_valid_yaml():
    wf = Path(".github/workflows/daily_screen.yml")
    assert wf.exists()
    parsed = yaml.safe_load(wf.read_text())
    assert "schedule" in parsed[True] or "schedule" in parsed.get("on", {})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_build_ui.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `screener/build_ui.py` and `.github/workflows/daily_screen.yml`**

- In `screener/build_ui.py`:
  - Serialize `snapshot` with `json.dumps(snapshot).replace("</", "<\\/")` into `<script id="screener-data" type="application/json">`.
  - Use exact `uiuxpromax` dark palette CSS custom properties (`--bg: #020617`, `--card: #0E1223`, `--surface: #1A1E2F`, `--border: #334155`, `--text: #F8FAFC`, `--muted: #94A3B8`, `--bull: #22C55E`, `--bear: #EF4444`, `--minervini: #38BDF8`, `--oneil: #F59E0B`, `--split: #F97316`), `tabular-nums`, `viewport-fit=cover`, `env(safe-area-inset-*)`, `overscroll-behavior: contain`, max-width `480px` centered single-column mobile layout (`0` horizontal overflow at `390px`), `min-height: 44px; min-width: 44px` touch targets with `>= 8px` gaps, inline SVGs only (no emoji UI icons).
  - Render Market Status banner with O'Neil status, Minervini status, distribution days, Stage 2 breadth `%`, and `SPLIT` badge + reason when split.
  - Render filter pills (`All`, `Both`, `Minervini`, `O'Neil`, `Split`, `New`, `Code 33`) + sort dropdown (`Dual Best`, `Minervini`, `O'Neil`, `RS (est.)`).
  - Render stock cards (ticker, sector, price, `% change`, `RS (est.)`, `NEW` / `Day N`, Recommendation badge, `CODE 33`, `SPLIT`, `Earnings in Xd` warning, Minervini & O'Neil score bars, 1-line `split_reason`).
  - Render empty-state card when `main_list` is empty (`No stocks pass all 8 Trend Template rules today`).
  - Render collapsible `<details>` Near-Miss Watch list (`7/8 rules`, showing exact `failed_rules[0]`).
  - Interactive bottom Detail Sheet (tap card to open, Esc/backdrop/44px close button to dismiss): displays 8-rule Trend Template checklist, CAN SLIM `C-A-N-S-L-I-M` card (`Manual check` on N, `Inst. % (snapshot)` on I), and Quarterly EPS/Sales/Net Margin table with `source` & `period_end` provenance tags (`—` when `None`).
  - Persistent footer: `"Screening tool only — not investment advice"`.
- In `.github/workflows/daily_screen.yml`:
  - Trigger on `schedule: - cron: "30 22 * * 1-5"` and `workflow_dispatch`.
  - Permissions: `contents: write`, `pages: write`, `id-token: write`.
  - Steps: checkout -> setup Python 3.12 -> pip install `-r requirements.txt` -> run `pytest -q` -> run `python -m screener.pipeline --out data/latest.json --state data/state.json` -> run `python -m screener.build_ui --in data/latest.json --out site/index.html` -> commit/push `data/latest.json` and `data/state.json` if changed -> `actions/configure-pages@v5` -> `actions/upload-pages-artifact@v3` (`path: site`) -> `actions/deploy-pages@v4`.

- [ ] **Step 4: Run test suite & verify full suite passes**

Run: `pytest -v`
Expected: PASS (all tests green)

- [ ] **Step 5: Commit**

```bash
git add screener/build_ui.py .github/workflows/daily_screen.yml tests/test_build_ui.py
git commit -m "feat: add uiuxpromax mobile UI builder and daily GitHub Pages workflow"
```
