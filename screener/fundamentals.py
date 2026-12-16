from __future__ import annotations

from datetime import date, datetime, timezone
import math
import os
import time
from typing import Any
import requests

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
DEFAULT_SEC_USER_AGENT = "USGrowthScreener research@us-growth-screener.org"
SEC_HEADERS = {"User-Agent": os.environ.get("SEC_USER_AGENT", "").strip() or DEFAULT_SEC_USER_AGENT}


def _get_sec_headers() -> dict[str, str]:
    ua = os.environ.get("SEC_USER_AGENT", "").strip() or SEC_HEADERS["User-Agent"]
    return {"User-Agent": ua}

VALID_PERIOD_FORMS = {"10-Q", "10-Q/A", "10-K", "10-K/A"}
VALID_ANNUAL_FORMS = {"10-K", "10-K/A"}

EPS_TAGS = ["EarningsPerShareDiluted", "EarningsPerShareBasic"]
REV_TAGS = [
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
]
NI_TAGS = ["NetIncomeLoss", "ProfitLoss"]
EQUITY_TAGS = [
    "StockholdersEquity",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
]


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _parse_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def compute_yoy_growth(curr: float | None, prev: float | None) -> tuple[float | None, bool]:
    curr_f = _safe_float(curr)
    prev_f = _safe_float(prev)
    if curr_f is None or prev_f is None:
        return None, False
    if abs(prev_f) < 0.01:
        return None, False
    if prev_f < 0 and curr_f > 0:
        return round(((curr_f - prev_f) / abs(prev_f)) * 100.0, 2), True
    if prev_f < 0:
        return None, False
    return round(((curr_f - prev_f) / prev_f) * 100.0, 2), False


def _collect_period_facts(
    us_gaap: dict[str, Any], tags: list[str], preferred_units: tuple[str, ...]
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Return (quarters_by_end, annuals_by_end) with derived Q4s from 10-K - 9M YTD."""
    q_entries: dict[tuple[str, str], tuple[int, str, dict[str, Any]]] = {}
    ytd9_entries: dict[tuple[str, str], tuple[int, str, dict[str, Any]]] = {}
    fy_entries: dict[tuple[str, str], tuple[int, str, dict[str, Any]]] = {}

    for prio, tag in enumerate(tags):
        node = us_gaap.get(tag)
        if not node or "units" not in node:
            continue
        units = node["units"]
        chosen_list: list[dict[str, Any]] = []
        for u in preferred_units:
            if u in units:
                chosen_list = units[u]
                break
        if not chosen_list and units:
            chosen_list = next(iter(units.values()))

        for item in chosen_list:
            form = str(item.get("form", "")).strip().upper()
            if form not in VALID_PERIOD_FORMS:
                continue
            start_s = item.get("start")
            end_s = item.get("end")
            val_f = _safe_float(item.get("val"))
            if start_s is None or end_s is None or val_f is None:
                continue
            start_dt = _parse_date(start_s)
            end_dt = _parse_date(end_s)
            if not start_dt or not end_dt:
                continue
            days = (end_dt - start_dt).days
            filed = str(item.get("filed", ""))
            key = (start_s[:10], end_s[:10])
            rec = {
                "start": start_s[:10],
                "end": end_s[:10],
                "start_dt": start_dt,
                "end_dt": end_dt,
                "val": val_f,
                "form": form,
                "filed": filed,
                "prio": prio,
            }

            if 70 <= days <= 110:
                bucket = q_entries
            elif 250 <= days <= 290:
                bucket = ytd9_entries
            elif 345 <= days <= 385 and form in VALID_ANNUAL_FORMS:
                bucket = fy_entries
            else:
                continue

            existing = bucket.get(key)
            if existing is None or (prio < existing[0]) or (prio == existing[0] and filed >= existing[1]):
                bucket[key] = (prio, filed, rec)

    q_by_end: dict[str, dict[str, Any]] = {}
    for _, _, rec in q_entries.values():
        end = rec["end"]
        cur = q_by_end.get(end)
        if cur is None or rec["prio"] < cur["prio"] or (rec["prio"] == cur["prio"] and rec["filed"] >= cur["filed"]):
            q_by_end[end] = rec

    fy_by_end: dict[str, dict[str, Any]] = {}
    for _, _, rec in fy_entries.values():
        end = rec["end"]
        cur = fy_by_end.get(end)
        if cur is None or rec["prio"] < cur["prio"] or (rec["prio"] == cur["prio"] and rec["filed"] >= cur["filed"]):
            fy_by_end[end] = rec

    # Derive Q4 where 10-K annual exists without a standalone Q4
    ytd9_list = [r for _, _, r in ytd9_entries.values()]
    for fy_end, fy_rec in fy_by_end.items():
        has_q4 = any(abs((q["end_dt"] - fy_rec["end_dt"]).days) <= 15 for q in q_by_end.values())
        if has_q4:
            continue
        matching_ytd = [
            y
            for y in ytd9_list
            if abs((y["start_dt"] - fy_rec["start_dt"]).days) <= 10
            and 70 <= (fy_rec["end_dt"] - y["end_dt"]).days <= 115
        ]
        if matching_ytd:
            ytd = max(matching_ytd, key=lambda r: (-r["prio"], r["filed"]))
            q4_val = fy_rec["val"] - ytd["val"]
            q_by_end[fy_end] = {
                "start": ytd["end"],
                "end": fy_end,
                "start_dt": ytd["end_dt"],
                "end_dt": fy_rec["end_dt"],
                "val": q4_val,
                "form": f"{fy_rec['form']} (Q4 derived)",
                "filed": fy_rec["filed"],
                "prio": fy_rec["prio"],
            }
            continue

        # Fallback: sum Q1+Q2+Q3 standalone quarters within same fiscal year
        sub_qs = [
            q
            for q in q_by_end.values()
            if q["start_dt"] >= fy_rec["start_dt"]
            and q["end_dt"] < fy_rec["end_dt"]
            and (fy_rec["end_dt"] - q["end_dt"]).days >= 60
        ]
        if len(sub_qs) == 3:
            q4_val = fy_rec["val"] - sum(q["val"] for q in sub_qs)
            latest_q3_end = max(q["end_dt"] for q in sub_qs)
            q_by_end[fy_end] = {
                "start": latest_q3_end.strftime("%Y-%m-%d"),
                "end": fy_end,
                "start_dt": latest_q3_end,
                "end_dt": fy_rec["end_dt"],
                "val": q4_val,
                "form": f"{fy_rec['form']} (Q4 derived)",
                "filed": fy_rec["filed"],
                "prio": fy_rec["prio"],
            }

    return q_by_end, fy_by_end


def _find_prior_year(target_end: date, series_by_end: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    best = None
    best_diff = 999
    for rec in series_by_end.values():
        gap = (target_end - rec["end_dt"]).days
        if 345 <= gap <= 385:
            diff = abs(gap - 365)
            if diff < best_diff:
                best_diff = diff
                best = rec
    return best


def _extract_latest_equity(us_gaap: dict[str, Any]) -> float | None:
    candidates: list[tuple[date, int, str, float]] = []
    for prio, tag in enumerate(EQUITY_TAGS):
        node = us_gaap.get(tag)
        if not node or "units" not in node:
            continue
        usd_list = node["units"].get("USD") or []
        for item in usd_list:
            form = str(item.get("form", "")).strip().upper()
            if form not in VALID_PERIOD_FORMS:
                continue
            end_dt = _parse_date(item.get("end"))
            val_f = _safe_float(item.get("val"))
            if end_dt is None or val_f is None:
                continue
            candidates.append((end_dt, -prio, str(item.get("filed", "")), val_f))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][3]


def extract_sec_fundamentals(companyfacts: dict[str, Any]) -> dict[str, Any]:
    us_gaap = companyfacts.get("facts", {}).get("us-gaap", {})
    eps_q, eps_fy = _collect_period_facts(us_gaap, EPS_TAGS, ("USD/shares", "USD / shares"))
    rev_q, _ = _collect_period_facts(us_gaap, REV_TAGS, ("USD",))
    ni_q, ni_fy = _collect_period_facts(us_gaap, NI_TAGS, ("USD",))
    equity = _extract_latest_equity(us_gaap)

    all_ends = sorted(set(eps_q.keys()) | set(rev_q.keys()) | set(ni_q.keys()), reverse=True)[:12]
    quarters: list[dict[str, Any]] = []
    for end in all_ends:
        end_dt = _parse_date(end)
        if not end_dt:
            continue
        e_rec = eps_q.get(end)
        r_rec = rev_q.get(end)
        n_rec = ni_q.get(end)

        eps_val = round(e_rec["val"], 4) if e_rec else None
        eps_prev = _find_prior_year(end_dt, eps_q) if e_rec else None
        eps_yoy, turnaround = compute_yoy_growth(eps_val, eps_prev["val"] if eps_prev else None)

        rev_val = round(r_rec["val"], 2) if r_rec else None
        rev_prev = _find_prior_year(end_dt, rev_q) if r_rec else None
        rev_yoy, _ = compute_yoy_growth(rev_val, rev_prev["val"] if rev_prev else None)

        margin = None
        if n_rec and r_rec and r_rec["val"] > 0:
            margin = round((n_rec["val"] / r_rec["val"]) * 100.0, 2)

        form = (e_rec or r_rec or n_rec or {}).get("form", "")
        quarters.append(
            {
                "period_end": end,
                "form": form,
                "eps": eps_val,
                "eps_yoy_pct": eps_yoy,
                "turnaround": turnaround,
                "revenue": rev_val,
                "revenue_yoy_pct": rev_yoy,
                "net_margin_pct": margin,
                "source": "SEC EDGAR",
            }
        )

    # Code 33 check on latest 3 quarters with each metric present
    eps_yoys = [q["eps_yoy_pct"] for q in quarters if q["eps_yoy_pct"] is not None][:3]
    rev_yoys = [q["revenue_yoy_pct"] for q in quarters if q["revenue_yoy_pct"] is not None][:3]
    margins = [q["net_margin_pct"] for q in quarters if q["net_margin_pct"] is not None][:3]

    eps_accel = len(eps_yoys) == 3 and eps_yoys[0] > eps_yoys[1] > eps_yoys[2] and eps_yoys[0] > 0
    sales_accel = len(rev_yoys) == 3 and rev_yoys[0] > rev_yoys[1] > rev_yoys[2] and rev_yoys[0] > 0
    margin_exp = len(margins) == 3 and margins[0] > margins[1] > margins[2] and margins[0] > 0
    code_33 = bool(eps_accel and sales_accel and margin_exp)

    # Annual EPS growth & consistency
    fy_ends = sorted(eps_fy.keys(), reverse=True)
    annual_eps: list[dict[str, Any]] = []
    for fy_end in fy_ends[:5]:
        cur = eps_fy[fy_end]
        prev = _find_prior_year(cur["end_dt"], eps_fy)
        yoy, _ = compute_yoy_growth(cur["val"], prev["val"] if prev else None)
        annual_eps.append({"fy": fy_end[:4], "period_end": fy_end, "eps": round(cur["val"], 4), "eps_yoy_pct": yoy})

    annual_yoy_vals = [a["eps_yoy_pct"] for a in annual_eps if a["eps_yoy_pct"] is not None][:3]
    annual_consistent = len(annual_yoy_vals) >= 2 and all(g >= 15.0 for g in annual_yoy_vals)
    annual_3yr_cagr: float | None = None
    if len(annual_eps) >= 4 and annual_eps[0]["eps"] > 0 and annual_eps[3]["eps"] > 0:
        annual_3yr_cagr = round((((annual_eps[0]["eps"] / annual_eps[3]["eps"]) ** (1.0 / 3.0)) - 1.0) * 100.0, 2)
    elif len(annual_eps) >= 3 and annual_eps[0]["eps"] > 0 and annual_eps[2]["eps"] > 0:
        annual_3yr_cagr = round((((annual_eps[0]["eps"] / annual_eps[2]["eps"]) ** 0.5) - 1.0) * 100.0, 2)
    elif annual_yoy_vals:
        annual_3yr_cagr = round(sum(annual_yoy_vals) / len(annual_yoy_vals), 2)

    # ROE
    roe_pct: float | None = None
    if equity is not None and equity > 0:
        ni_q_ends = sorted(ni_q.keys(), reverse=True)
        ttm_ni: float | None = None
        if len(ni_q_ends) >= 4:
            span = (ni_q[ni_q_ends[0]]["end_dt"] - ni_q[ni_q_ends[3]]["start_dt"]).days
            if 335 <= span <= 390:
                ttm_ni = sum(ni_q[k]["val"] for k in ni_q_ends[:4])
        if ttm_ni is None and ni_fy:
            latest_ni_fy = sorted(ni_fy.keys(), reverse=True)[0]
            ttm_ni = ni_fy[latest_ni_fy]["val"]
        if ttm_ni is not None:
            roe_pct = round((ttm_ni / equity) * 100.0, 2)

    latest_q_eps = next((q["eps_yoy_pct"] for q in quarters if q["eps_yoy_pct"] is not None), None)
    latest_q_sales = next((q["revenue_yoy_pct"] for q in quarters if q["revenue_yoy_pct"] is not None), None)
    as_of_period = quarters[0]["period_end"] if quarters else (annual_eps[0]["period_end"] if annual_eps else None)

    return {
        "quarters": quarters[:8],
        "annual_eps": annual_eps,
        "code_33": code_33,
        "eps_accelerating_3q": eps_accel,
        "sales_accelerating_3q": sales_accel,
        "margin_expanding_3q": margin_exp,
        "latest_q_eps_yoy": latest_q_eps,
        "latest_q_sales_yoy": latest_q_sales,
        "annual_eps_3yr_cagr": annual_3yr_cagr,
        "annual_eps_consistent_3yr": annual_consistent,
        "roe_pct": roe_pct,
        "fundamental_source": "SEC EDGAR",
        "as_of_period": as_of_period,
    }


def _extract_days_to_earnings(yf_info: dict[str, Any]) -> int | None:
    ts = yf_info.get("earningsTimestamp") or yf_info.get("earningsTimestampStart")
    if ts is None:
        return None
    try:
        earn_dt = datetime.fromtimestamp(float(ts), tz=timezone.utc).date()
        delta = (earn_dt - datetime.now(timezone.utc).date()).days
        return delta if 0 <= delta <= 365 else None
    except (TypeError, ValueError, OSError):
        return None


def _extract_yf_quarterly_fallback(yf_quarterly: Any) -> list[dict[str, Any]]:
    if yf_quarterly is None or getattr(yf_quarterly, "empty", True):
        return []
    cols = sorted(list(yf_quarterly.columns), reverse=True)
    idx = {str(i).lower(): i for i in yf_quarterly.index}
    rev_key = idx.get("total revenue") or idx.get("operating revenue")
    ni_key = idx.get("net income")
    eps_key = idx.get("diluted eps") or idx.get("basic eps")

    out: list[dict[str, Any]] = []
    for col in cols[:8]:
        rev = _safe_float(yf_quarterly.loc[rev_key, col]) if rev_key is not None else None
        ni = _safe_float(yf_quarterly.loc[ni_key, col]) if ni_key is not None else None
        eps = _safe_float(yf_quarterly.loc[eps_key, col]) if eps_key is not None else None
        margin = round((ni / rev) * 100.0, 2) if (ni is not None and rev is not None and rev > 0) else None
        p_str = col.strftime("%Y-%m-%d") if hasattr(col, "strftime") else str(col)[:10]
        out.append(
            {
                "period_end": p_str,
                "form": "YF-Q",
                "eps": round(eps, 4) if eps is not None else None,
                "eps_yoy_pct": None,
                "turnaround": False,
                "revenue": round(rev, 2) if rev is not None else None,
                "revenue_yoy_pct": None,
                "net_margin_pct": margin,
                "source": "Yahoo Finance",
            }
        )
    return out


def merge_yfinance_supplement(
    sec_data: dict[str, Any] | None, yf_info: dict[str, Any], yf_quarterly: Any | None = None
) -> dict[str, Any]:
    has_sec = sec_data is not None
    base = dict(sec_data) if has_sec else {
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
        "fundamental_source": "Yahoo Finance" if yf_info else "[UNVERIFIED]",
        "as_of_period": None,
    }

    if not base["quarters"] and yf_quarterly is not None:
        base["quarters"] = _extract_yf_quarterly_fallback(yf_quarterly)
        if base["quarters"] and not has_sec:
            base["fundamental_source"] = "Yahoo Finance"
            base["as_of_period"] = base["quarters"][0]["period_end"]

    # Backfill growth/ROE from Yahoo ONLY when SEC EDGAR data was unavailable (ADR / missing CIK)
    if not has_sec:
        yf_eps = _safe_float(yf_info.get("earningsQuarterlyGrowth"))
        yf_rev = _safe_float(yf_info.get("revenueGrowth"))
        yf_roe = _safe_float(yf_info.get("returnOnEquity"))
        if base.get("latest_q_eps_yoy") is None and yf_eps is not None:
            base["latest_q_eps_yoy"] = round(yf_eps * 100.0, 2)
        if base.get("latest_q_sales_yoy") is None and yf_rev is not None:
            base["latest_q_sales_yoy"] = round(yf_rev * 100.0, 2)
        if base.get("roe_pct") is None and yf_roe is not None:
            base["roe_pct"] = round(yf_roe * 100.0, 2)

    inst = _safe_float(yf_info.get("heldPercentInstitutions"))
    inst_pct = round(inst * 100.0, 2) if inst is not None else None

    base.update(
        {
            "sector": yf_info.get("sector"),
            "industry": yf_info.get("industry"),
            "market_cap": _safe_float(yf_info.get("marketCap")),
            "float_shares": _safe_float(yf_info.get("floatShares")),
            "inst_ownership_pct": inst_pct,
            "days_to_earnings": _extract_days_to_earnings(yf_info),
        }
    )
    return base


def load_sec_cik_map(session: Any | None = None) -> dict[str, str]:
    sess = session or requests.Session()
    try:
        resp = sess.get(SEC_TICKERS_URL, headers=_get_sec_headers(), timeout=20)
        resp.raise_for_status()
        raw = resp.json()
    except Exception:
        return {}
    mapping: dict[str, str] = {}
    for entry in raw.values():
        ticker = str(entry.get("ticker", "")).strip().upper()
        cik = entry.get("cik_str")
        if ticker and cik is not None:
            cik_pad = f"{int(cik):010d}"
            mapping[ticker] = cik_pad
            mapping[ticker.replace(".", "-")] = cik_pad
    return mapping


def fetch_company_fundamentals(
    ticker: str,
    cik_map: dict[str, str],
    session: Any | None = None,
    yf_ticker_obj: Any | None = None,
    rate_limit_s: float = 0.13,
) -> dict[str, Any]:
    sess = session or requests.Session()
    sec_data: dict[str, Any] | None = None
    cik = cik_map.get(ticker.upper())
    if cik:
        try:
            if isinstance(sess, requests.Session) and rate_limit_s > 0:
                time.sleep(rate_limit_s)
            resp = sess.get(SEC_FACTS_URL.format(cik=cik), headers=_get_sec_headers(), timeout=20)
            if resp.status_code == 200:
                sec_data = extract_sec_fundamentals(resp.json())
        except Exception:
            sec_data = None

    yf_info: dict[str, Any] = {}
    yf_q = None
    try:
        if yf_ticker_obj is None:
            import yfinance as yf

            yf_ticker_obj = yf.Ticker(ticker)
        yf_info = yf_ticker_obj.info or {}
        if not sec_data or not sec_data.get("quarters"):
            yf_q = getattr(yf_ticker_obj, "quarterly_income_stmt", None)
    except Exception:
        yf_info = {}
        yf_q = None

    try:
        return merge_yfinance_supplement(sec_data, yf_info, yf_q)
    except Exception:
        return merge_yfinance_supplement(sec_data, {}, None)
