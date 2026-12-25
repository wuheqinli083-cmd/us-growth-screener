from __future__ import annotations

from datetime import date, datetime, timezone
import html
import json
import logging
import math
import os
import re
import time
from typing import Any
from urllib.parse import quote
import requests

logger = logging.getLogger(__name__)

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
DEFAULT_SEC_USER_AGENT = "USGrowthScreener research@example.org"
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


def _extract_latest_shares(facts_root: dict[str, Any]) -> float | None:
    candidates: list[tuple[date, int, str, float]] = []
    sources = (
        ("dei", "EntityCommonStockSharesOutstanding", 0),
        ("us-gaap", "CommonStockSharesOutstanding", 1),
    )
    for ns, tag, prio in sources:
        node = facts_root.get(ns, {}).get(tag)
        if not node or "units" not in node:
            continue
        units = node["units"]
        share_list = units.get("shares") or (next(iter(units.values())) if units else [])
        for item in share_list:
            form = str(item.get("form", "")).strip().upper()
            if form not in VALID_PERIOD_FORMS:
                continue
            end_dt = _parse_date(item.get("end"))
            val_f = _safe_float(item.get("val"))
            if end_dt is None or val_f is None or val_f <= 0:
                continue
            candidates.append((end_dt, -prio, str(item.get("filed", "")), val_f))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][3]


def extract_sec_fundamentals(companyfacts: dict[str, Any]) -> dict[str, Any]:
    facts_root = companyfacts.get("facts", {})
    us_gaap = facts_root.get("us-gaap", {})
    eps_q, eps_fy = _collect_period_facts(us_gaap, EPS_TAGS, ("USD/shares", "USD / shares"))
    rev_q, _ = _collect_period_facts(us_gaap, REV_TAGS, ("USD",))
    ni_q, ni_fy = _collect_period_facts(us_gaap, NI_TAGS, ("USD",))
    equity = _extract_latest_equity(us_gaap)
    shares_outstanding = _extract_latest_shares(facts_root)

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
    latest_ni_fy_end = sorted(ni_fy.keys(), reverse=True)[0] if (roe_pct is not None and ni_fy) else None
    as_of_period = (
        quarters[0]["period_end"]
        if quarters
        else (annual_eps[0]["period_end"] if annual_eps else latest_ni_fy_end)
    )
    has_sec_statements = bool(quarters or annual_eps or roe_pct is not None)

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
        "shares_outstanding": shares_outstanding,
        "fundamental_source": "SEC EDGAR" if has_sec_statements else "[UNVERIFIED]",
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


_INFO_CORE_KEYS = ("sector", "industry", "marketCap", "floatShares", "heldPercentInstitutions")
_INFO_COMPLETE_KEYS = ("sector", "marketCap", "floatShares", "heldPercentInstitutions")
_SVELTEKIT_SCRIPT_RE = re.compile(
    r'<script\b[^>]*data-sveltekit-fetched[^>]*data-url="([^"]+)"[^>]*>(.*?)</script>',
    re.S | re.I,
)
_BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _has_useful_info(info: dict[str, Any] | None) -> bool:
    return bool(info) and any(info.get(k) is not None for k in _INFO_CORE_KEYS)


def _unwrap_raw(val: Any) -> Any:
    if isinstance(val, dict) and "raw" in val:
        return val["raw"]
    return val


def _extract_yf_quarterly_fallback(yf_quarterly: Any) -> list[dict[str, Any]]:
    if yf_quarterly is None or getattr(yf_quarterly, "empty", True):
        return []
    cols = sorted(list(yf_quarterly.columns), reverse=True)
    idx = {str(i).lower(): i for i in yf_quarterly.index}
    rev_key = idx.get("total revenue") or idx.get("operating revenue")
    ni_key = idx.get("net income")
    eps_key = idx.get("diluted eps") or idx.get("basic eps")

    out: list[dict[str, Any]] = []
    for col in cols[:12]:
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

    if len(out) >= 5:
        for i in range(len(out)):
            if i + 4 >= len(out):
                break
            d_curr = _parse_date(out[i]["period_end"])
            d_prev = _parse_date(out[i + 4]["period_end"])
            if (d_curr is not None and d_prev is not None and 320 <= (d_curr - d_prev).days <= 410) or (
                d_curr is None or d_prev is None
            ):
                eps_yoy, turnaround = compute_yoy_growth(out[i]["eps"], out[i + 4]["eps"])
                rev_yoy, _ = compute_yoy_growth(out[i]["revenue"], out[i + 4]["revenue"])
                out[i]["eps_yoy_pct"] = eps_yoy
                out[i]["turnaround"] = turnaround
                out[i]["revenue_yoy_pct"] = rev_yoy

    return out[:8]


def _parse_yahoo_quote_page_html(html_text: str, ticker: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not html_text:
        return out
    target_sym = ticker.upper() if ticker else None
    today_ts = int(datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())

    for raw_url, content in _SVELTEKIT_SCRIPT_RE.findall(html_text):
        url = html.unescape(raw_url)
        if "/v10/finance/quoteSummary/" not in url and "/v7/finance/quote" not in url:
            continue
        try:
            wrap = json.loads(content)
            body = json.loads(wrap["body"]) if isinstance(wrap.get("body"), str) else wrap.get("body")
        except (TypeError, ValueError, KeyError):
            continue
        if not isinstance(body, dict):
            continue

        if "/v10/finance/quoteSummary/" in url:
            results = (body.get("quoteSummary") or {}).get("result") or []
            if not results or not isinstance(results[0], dict):
                continue
            res = results[0]
            sp = res.get("summaryProfile") or {}
            ap = res.get("assetProfile") or {}
            sd = res.get("summaryDetail") or {}
            pr = res.get("price") or {}
            dks = res.get("defaultKeyStatistics") or {}
            fd = res.get("financialData") or {}
            ce = res.get("calendarEvents") or {}

            candidates = {
                "sector": sp.get("sector") or ap.get("sector"),
                "industry": sp.get("industry") or ap.get("industry"),
                "marketCap": _unwrap_raw(sd.get("marketCap")) if sd.get("marketCap") is not None else _unwrap_raw(pr.get("marketCap")),
                "floatShares": _unwrap_raw(dks.get("floatShares")),
                "heldPercentInstitutions": _unwrap_raw(dks.get("heldPercentInstitutions")),
                "earningsQuarterlyGrowth": _unwrap_raw(dks.get("earningsQuarterlyGrowth")),
                "revenueGrowth": _unwrap_raw(fd.get("revenueGrowth")),
                "returnOnEquity": _unwrap_raw(fd.get("returnOnEquity")),
            }
            for k, v in candidates.items():
                if v is not None and out.get(k) is None:
                    out[k] = v

            earn_dates = (ce.get("earnings") or {}).get("earningsDate") or []
            raw_ts_list = []
            for item in earn_dates:
                ts_f = _safe_float(_unwrap_raw(item))
                if ts_f is not None:
                    raw_ts_list.append(int(ts_f))
            if raw_ts_list and out.get("earningsTimestamp") is None:
                future_ts = [t for t in raw_ts_list if t >= today_ts]
                out["earningsTimestamp"] = future_ts[0] if future_ts else raw_ts_list[0]

        elif "/v7/finance/quote" in url:
            results = (body.get("quoteResponse") or {}).get("result") or []
            for item in results:
                if not isinstance(item, dict):
                    continue
                sym = str(item.get("symbol", "")).upper()
                if target_sym and sym != target_sym:
                    continue
                for k in ("marketCap", "earningsTimestamp", "earningsTimestampStart"):
                    val = _unwrap_raw(item.get(k))
                    if val is not None and out.get(k) is None:
                        out[k] = val
                if target_sym:
                    break

    return {k: v for k, v in out.items() if v is not None}


def _get_ssr_session(runtime_state: dict[str, Any]) -> Any:
    sess = runtime_state.get("_ssr_session")
    if sess is not None:
        return sess
    try:
        from curl_cffi import requests as cffi_requests

        sess = cffi_requests.Session(impersonate="chrome")
    except Exception:
        sess = requests.Session()
        sess.headers.update({"User-Agent": _BROWSER_UA})
    runtime_state["_ssr_session"] = sess
    return sess


def _fetch_yahoo_quote_page_info(
    ticker: str,
    max_retries: int = 2,
    base_delay: float = 0.5,
    rate_limit_s: float = 0.15,
    runtime_state: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str | None]:
    state = runtime_state if runtime_state is not None else {}
    sess = _get_ssr_session(state)
    url = f"https://finance.yahoo.com/quote/{quote(ticker, safe='')}/"
    if rate_limit_s > 0:
        time.sleep(rate_limit_s)

    last_err = "SSREmpty"
    for attempt in range(max_retries + 1):
        try:
            resp = sess.get(url, timeout=15)
            status = getattr(resp, "status_code", 0)
            if status == 200:
                parsed = _parse_yahoo_quote_page_html(resp.text, ticker=ticker)
                if _has_useful_info(parsed):
                    return parsed, None
                return parsed, "SSREmpty"
            last_err = f"SSR_HTTP_{status}"
            logger.warning("Yahoo SSR HTTP %s for %s (attempt %d/%d)", status, ticker, attempt + 1, max_retries + 1)
            if status in (429, 500, 502, 503, 504) and attempt < max_retries:
                time.sleep(base_delay * (2 ** attempt))
                continue
            return {}, last_err
        except Exception as exc:
            last_err = f"SSR_{type(exc).__name__}"
            logger.warning("Yahoo SSR error for %s: %s: %s", ticker, type(exc).__name__, str(exc)[:150])
            if attempt < max_retries:
                time.sleep(base_delay * (2 ** attempt))
                continue
            return {}, last_err
    return {}, last_err


def merge_yfinance_supplement(
    sec_data: dict[str, Any] | None,
    yf_info: dict[str, Any],
    yf_quarterly: Any | None = None,
    close_price: float | None = None,
) -> dict[str, Any]:
    has_sec_fundamentals = bool(
        sec_data
        and (
            sec_data.get("quarters")
            or sec_data.get("annual_eps")
            or sec_data.get("roe_pct") is not None
        )
    )
    base = dict(sec_data) if has_sec_fundamentals else {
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
        "shares_outstanding": None,
        "fundamental_source": "[UNVERIFIED]",
        "as_of_period": None,
    }

    if not base.get("quarters") and yf_quarterly is not None:
        base["quarters"] = _extract_yf_quarterly_fallback(yf_quarterly)
        if base["quarters"] and not has_sec_fundamentals:
            qs = base["quarters"]
            base["as_of_period"] = qs[0]["period_end"]
            base["latest_q_eps_yoy"] = next((q["eps_yoy_pct"] for q in qs if q["eps_yoy_pct"] is not None), None)
            base["latest_q_sales_yoy"] = next((q["revenue_yoy_pct"] for q in qs if q["revenue_yoy_pct"] is not None), None)
            eps_yoys = [q["eps_yoy_pct"] for q in qs if q["eps_yoy_pct"] is not None][:3]
            rev_yoys = [q["revenue_yoy_pct"] for q in qs if q["revenue_yoy_pct"] is not None][:3]
            margins = [q["net_margin_pct"] for q in qs if q["net_margin_pct"] is not None][:3]
            eps_accel = len(eps_yoys) == 3 and eps_yoys[0] > eps_yoys[1] > eps_yoys[2] and eps_yoys[0] > 0
            sales_accel = len(rev_yoys) == 3 and rev_yoys[0] > rev_yoys[1] > rev_yoys[2] and rev_yoys[0] > 0
            margin_exp = len(margins) == 3 and margins[0] > margins[1] > margins[2] and margins[0] > 0
            base["eps_accelerating_3q"] = eps_accel
            base["sales_accelerating_3q"] = sales_accel
            base["margin_expanding_3q"] = margin_exp
            base["code_33"] = bool(eps_accel and sales_accel and margin_exp)

    # Backfill growth/ROE from Yahoo ONLY when SEC EDGAR financial statements were unavailable (ADR / 20-F / missing CIK)
    if not has_sec_fundamentals:
        yf_eps = _safe_float(yf_info.get("earningsQuarterlyGrowth"))
        yf_rev = _safe_float(yf_info.get("revenueGrowth"))
        yf_roe = _safe_float(yf_info.get("returnOnEquity"))
        if base.get("latest_q_eps_yoy") is None and yf_eps is not None:
            base["latest_q_eps_yoy"] = round(yf_eps * 100.0, 2)
        if base.get("latest_q_sales_yoy") is None and yf_rev is not None:
            base["latest_q_sales_yoy"] = round(yf_rev * 100.0, 2)
        if base.get("roe_pct") is None and yf_roe is not None:
            base["roe_pct"] = round(yf_roe * 100.0, 2)
        has_yf_statements = bool(
            base.get("quarters")
            or base.get("latest_q_eps_yoy") is not None
            or base.get("latest_q_sales_yoy") is not None
            or base.get("roe_pct") is not None
        )
        base["fundamental_source"] = "Yahoo Finance" if has_yf_statements else "[UNVERIFIED]"

    market_cap = _safe_float(yf_info.get("marketCap"))
    shares_out = _safe_float(sec_data.get("shares_outstanding")) if sec_data else None
    if market_cap is None and shares_out is not None and shares_out > 0 and close_price is not None and close_price > 0:
        market_cap = round(shares_out * float(close_price), 2)

    inst = _safe_float(yf_info.get("heldPercentInstitutions"))
    inst_pct = round(inst * 100.0, 2) if inst is not None else None

    base.update(
        {
            "sector": yf_info.get("sector"),
            "industry": yf_info.get("industry"),
            "market_cap": market_cap,
            "float_shares": _safe_float(yf_info.get("floatShares")),
            "inst_ownership_pct": inst_pct,
            "days_to_earnings": _extract_days_to_earnings(yf_info),
            "shares_outstanding": shares_out,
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
    close_price: float | None = None,
    runtime_state: dict[str, Any] | None = None,
    info_rate_limit_s: float = 0.15,
    max_info_retries: int = 2,
    allow_ssr_fallback: bool | None = None,
    ssr_fetcher: Any | None = None,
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
        except Exception as exc:
            logger.warning("SEC companyfacts failed for %s (CIK %s): %s", ticker, cik, type(exc).__name__)
            sec_data = None

    is_live_yf = yf_ticker_obj is None
    use_ssr = is_live_yf if allow_ssr_fallback is None else allow_ssr_fallback
    state = runtime_state if runtime_state is not None else {}

    yf_info: dict[str, Any] = {}
    yf_q = None
    info_source = "none"
    info_error: str | None = None

    if yf_ticker_obj is None:
        try:
            import yfinance as yf

            yf_ticker_obj = yf.Ticker(ticker)
        except Exception as exc:
            info_error = type(exc).__name__
            logger.warning("yfinance Ticker init failed for %s: %s: %s", ticker, type(exc).__name__, str(exc)[:150])

    # 1. Primary yfinance .info with polite rate limit, backoff retries, and 401 circuit breaker
    if yf_ticker_obj is not None and not (is_live_yf and state.get("skip_yf_info")):
        if is_live_yf and info_rate_limit_s > 0:
            time.sleep(info_rate_limit_s)
        for attempt in range(max_info_retries + 1):
            try:
                raw_info = yf_ticker_obj.info
                if isinstance(raw_info, dict) and _has_useful_info(raw_info):
                    yf_info = dict(raw_info)
                    info_source = "yfinance_info"
                    info_error = None
                    state["consecutive_yf_info_failures"] = 0
                    break
                info_error = "EmptyInfo"
                logger.warning(
                    "Empty yfinance .info for %s (attempt %d/%d)", ticker, attempt + 1, max_info_retries + 1
                )
                if not is_live_yf and attempt < max_info_retries:
                    time.sleep(0.5 * (2 ** attempt))
                    continue
                break
            except Exception as exc:
                msg = str(exc)
                low = msg.lower()
                is_auth_block = any(
                    tok in low for tok in ("401", "unauthorized", "invalid crumb", "unable to access")
                )
                info_error = f"{type(exc).__name__}:401" if is_auth_block else type(exc).__name__
                logger.warning("yfinance .info failed for %s: %s: %s", ticker, type(exc).__name__, msg[:200])
                if is_auth_block or attempt >= max_info_retries:
                    break
                time.sleep(0.5 * (2 ** attempt))

        if info_source == "none":
            fails = int(state.get("consecutive_yf_info_failures", 0)) + 1
            state["consecutive_yf_info_failures"] = fails
            if is_live_yf and fails >= 3:
                state["skip_yf_info"] = True
                logger.warning(
                    "Skipping yfinance .info for remaining tickers after %d consecutive failures; using fallback.",
                    fails,
                )
    elif is_live_yf and state.get("skip_yf_info"):
        info_error = "SkippedBlockedYfInfo"

    # 2. fast_info fallback for missing marketCap
    if yf_ticker_obj is not None and _safe_float(yf_info.get("marketCap")) is None:
        try:
            fi = getattr(yf_ticker_obj, "fast_info", None)
            mc = None
            if fi is not None:
                if hasattr(fi, "get"):
                    mc = fi.get("marketCap")
                if mc is None:
                    mc = getattr(fi, "market_cap", None)
            mc_f = _safe_float(mc)
            if mc_f is not None and mc_f > 0:
                yf_info["marketCap"] = mc_f
                if info_source == "none":
                    info_source = "fast_info"
        except Exception as exc:
            logger.warning("yfinance fast_info failed for %s: %s: %s", ticker, type(exc).__name__, str(exc)[:150])

    # 3. Yahoo Quote SSR HTML fallback when core metadata keys are missing
    if use_ssr and not all(yf_info.get(k) is not None for k in _INFO_COMPLETE_KEYS):
        if ssr_fetcher is not None:
            try:
                ssr_res = ssr_fetcher(ticker)
                if isinstance(ssr_res, tuple) and len(ssr_res) == 2:
                    ssr_info, ssr_err = ssr_res
                else:
                    ssr_info, ssr_err = ssr_res or {}, None
            except Exception as exc:
                ssr_info, ssr_err = {}, f"SSR_{type(exc).__name__}"
                logger.warning("SSR fetcher failed for %s: %s", ticker, type(exc).__name__)
        else:
            ssr_info, ssr_err = _fetch_yahoo_quote_page_info(
                ticker,
                max_retries=max_info_retries,
                rate_limit_s=info_rate_limit_s,
                runtime_state=state,
            )

        if isinstance(ssr_info, dict) and ssr_info:
            for k, v in ssr_info.items():
                if v is not None and yf_info.get(k) is None:
                    yf_info[k] = v
            if _has_useful_info(ssr_info) and info_source in ("none", "fast_info"):
                info_source = "yahoo_ssr"
        elif ssr_err and not _has_useful_info(yf_info):
            info_error = ssr_err

    # 4. Separate try/except for quarterly income statement fallback
    if yf_ticker_obj is not None and (not sec_data or not sec_data.get("quarters")):
        try:
            yf_q = getattr(yf_ticker_obj, "quarterly_income_stmt", None)
        except Exception as exc:
            logger.warning("yfinance quarterly_income_stmt failed for %s: %s", ticker, type(exc).__name__)
            yf_q = None

    ok = _has_useful_info(yf_info)
    try:
        merged = merge_yfinance_supplement(sec_data, yf_info, yf_q, close_price=close_price)
    except Exception as exc:
        logger.warning("merge_yfinance_supplement failed for %s: %s", ticker, type(exc).__name__)
        merged = merge_yfinance_supplement(sec_data, {}, None, close_price=close_price)

    merged["_info_meta"] = {
        "ok": ok,
        "source": info_source,
        "error": None if ok else (info_error or "EmptyInfo"),
    }
    return merged
