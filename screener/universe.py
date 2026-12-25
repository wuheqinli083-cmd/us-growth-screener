from __future__ import annotations

import os
import re
from typing import Any
import requests

NASDAQ_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
OTHER_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"

_NON_COMMON_NAME_RE = re.compile(
    r"\b(warrant|warrants|unit|units|right|rights|debenture|debentures|"
    r"subordinated|notes\s+due|acquisition\s+corp|spac|etn)\b",
    re.IGNORECASE,
)

_EXCHANGE_MAP = {
    "N": "NYSE",
    "A": "NYSE American",
}


def normalize_yahoo_ticker(symbol: str) -> str:
    return symbol.strip().upper().replace(".", "-")


def _is_non_common(raw_symbol: str, name: str, is_nasdaq: bool = False) -> bool:
    sym = raw_symbol.strip().upper()
    if not sym:
        return True
    if any(ch in sym for ch in ("$", "^", "/", " ")):
        return True
    if is_nasdaq and len(sym) == 5 and sym[-1] in ("W", "U", "R", "Z"):
        return True
    if not is_nasdaq and (
        sym.endswith((".W", ".WS", ".U", ".R", ".RT", ".WI", "-WT", "-UN", "-RT"))
        or ".WS." in sym
    ):
        return True
    name_clean = name.strip()
    if _NON_COMMON_NAME_RE.search(name_clean):
        return True
    lower = name_clean.lower()
    if re.search(r"\bpreferred\b", lower):
        if "common stock" not in lower or "preferred stock" in lower or "series " in lower:
            return True
    if "depositary" in lower and "american depositary" not in lower:
        return True
    return False


def _iter_pipe_rows(text: str) -> list[dict[str, str]]:
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n") if ln.strip()]
    if not lines:
        return []
    headers = [h.strip() for h in lines[0].split("|")]
    rows: list[dict[str, str]] = []
    for line in lines[1:]:
        if line.startswith("File Creation Time:"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < len(headers):
            continue
        rows.append(dict(zip(headers, parts)))
    return rows


def parse_nasdaq_listed(text: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in _iter_pipe_rows(text):
        sym = row.get("Symbol", "")
        name = row.get("Security Name", "")
        if row.get("ETF") == "Y" or row.get("Test Issue") == "Y" or row.get("NextShares") == "Y":
            continue
        if _is_non_common(sym, name, is_nasdaq=True):
            continue
        out.append(
            {
                "ticker": normalize_yahoo_ticker(sym),
                "raw_symbol": sym,
                "name": name,
                "exchange": "NASDAQ",
            }
        )
    return out


def parse_other_listed(text: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in _iter_pipe_rows(text):
        sym = row.get("ACT Symbol", "")
        name = row.get("Security Name", "")
        ex = row.get("Exchange", "")
        if ex not in _EXCHANGE_MAP:
            continue
        if row.get("ETF") == "Y" or row.get("Test Issue") == "Y":
            continue
        if _is_non_common(sym, name, is_nasdaq=False):
            continue
        out.append(
            {
                "ticker": normalize_yahoo_ticker(sym),
                "raw_symbol": sym,
                "name": name,
                "exchange": _EXCHANGE_MAP[ex],
            }
        )
    return out


def fetch_us_common_universe(session: Any | None = None) -> list[dict[str, str]]:
    sess = session or requests.Session()
    req_kwargs: dict[str, Any] = {"timeout": 20}
    if isinstance(sess, requests.Session):
        ua = os.environ.get("SEC_USER_AGENT", "").strip() or "USGrowthScreener research@example.org"
        req_kwargs["headers"] = {"User-Agent": ua}
    r_nasdaq = sess.get(NASDAQ_LISTED_URL, **req_kwargs)
    r_nasdaq.raise_for_status()
    r_other = sess.get(OTHER_LISTED_URL, **req_kwargs)
    r_other.raise_for_status()

    combined = parse_nasdaq_listed(r_nasdaq.text) + parse_other_listed(r_other.text)
    seen: set[str] = set()
    deduped: list[dict[str, str]] = []
    for item in combined:
        t = item["ticker"]
        if t not in seen:
            seen.add(t)
            deduped.append(item)
    return deduped
