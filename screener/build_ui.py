from __future__ import annotations

import argparse
from html import escape
import json
import math
from pathlib import Path
from typing import Any


def _sanitize_json(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json(v) for v in obj]
    return obj


def _trim_stock_for_ui(stock: dict[str, Any]) -> dict[str, Any]:
    tt = stock.get("trend_template") or {}
    rules = [
        {
            "label": r.get("label"),
            "passed": bool(r.get("passed")),
            "detail": r.get("detail"),
        }
        for r in (tt.get("rules") or [])
    ]

    breakdown = [
        {
            "label": item.get("label"),
            "pts": item.get("pts"),
            "max": item.get("max"),
        }
        for item in (stock.get("minervini_breakdown") or [])
    ]

    raw_letters = stock.get("oneil_letters") or {}
    letters: dict[str, Any] = {}
    for k in ("C", "A", "N", "S", "L", "I"):
        if k not in raw_letters:
            continue
        item = raw_letters[k] or {}
        trimmed: dict[str, Any] = {
            "pts": item.get("pts"),
            "max": item.get("max"),
            "label": item.get("label"),
        }
        if k == "N" and "manual_check" in item:
            trimmed["manual_check"] = item.get("manual_check")
        elif k == "L" and "sector_delta" in item:
            trimmed["sector_delta"] = item.get("sector_delta")
        elif k == "I" and "value" in item:
            trimmed["value"] = item.get("value")
        letters[k] = trimmed

    f = stock.get("fundamentals") or {}
    quarters = [
        {
            "period_end": q.get("period_end"),
            "source": q.get("source"),
            "eps": q.get("eps"),
            "eps_yoy_pct": q.get("eps_yoy_pct"),
            "turnaround": bool(q.get("turnaround")),
            "revenue": q.get("revenue"),
            "revenue_yoy_pct": q.get("revenue_yoy_pct"),
            "net_margin_pct": q.get("net_margin_pct"),
        }
        for q in (f.get("quarters") or [])
    ]
    annual_eps = [
        {
            "fy": a.get("fy"),
            "eps": a.get("eps"),
            "eps_yoy_pct": a.get("eps_yoy_pct"),
        }
        for a in (f.get("annual_eps") or [])
    ]

    return {
        "ticker": stock.get("ticker"),
        "name": stock.get("name"),
        "exchange": stock.get("exchange"),
        "sector": stock.get("sector"),
        "close": stock.get("close"),
        "daily_change_pct": stock.get("daily_change_pct"),
        "rs_est": stock.get("rs_est"),
        "minervini_score": stock.get("minervini_score"),
        "oneil_score": stock.get("oneil_score"),
        "badge": stock.get("badge"),
        "code_33": bool(stock.get("code_33")),
        "is_split": bool(stock.get("is_split")),
        "split_reason": stock.get("split_reason"),
        "earnings_warning_days": stock.get("earnings_warning_days"),
        "is_new_today": bool(stock.get("is_new_today")),
        "days_on_list": stock.get("days_on_list") or 0,
        "trend_template": {
            "passed_count": tt.get("passed_count"),
            "rules": rules,
        },
        "minervini_breakdown": breakdown,
        "oneil_letters": letters,
        "fundamentals": {
            "fundamental_source": f.get("fundamental_source"),
            "as_of_period": f.get("as_of_period"),
            "roe_pct": f.get("roe_pct"),
            "annual_eps_3yr_cagr": f.get("annual_eps_3yr_cagr"),
            "quarters": quarters,
            "annual_eps": annual_eps,
        },
    }


def _compute_info_coverage(clean_snapshot: dict[str, Any]) -> tuple[int, int, float]:
    stats = clean_snapshot.get("universe_stats") or {}
    if "info_attempted" in stats and stats.get("info_attempted") is not None:
        attempted = int(stats.get("info_attempted") or 0)
        succeeded = int(stats.get("info_succeeded") or 0)
        cov = float(stats.get("info_coverage_pct")) if stats.get("info_coverage_pct") is not None else (
            (succeeded / attempted * 100.0) if attempted > 0 else 100.0
        )
        return attempted, succeeded, cov

    all_stocks = (clean_snapshot.get("main_list") or []) + (clean_snapshot.get("near_miss_watch") or [])
    attempted = len(all_stocks)
    if attempted == 0:
        return 0, 0, 100.0
    succeeded = 0
    for s in all_stocks:
        f = s.get("fundamentals") or {}
        if (
            s.get("sector") is not None
            or f.get("market_cap") is not None
            or f.get("float_shares") is not None
            or f.get("inst_ownership_pct") is not None
        ):
            succeeded += 1
    return attempted, succeeded, round((succeeded / attempted) * 100.0, 1)


def _prepare_ui_snapshot(clean_snapshot: dict[str, Any]) -> dict[str, Any]:
    market = clean_snapshot.get("market") or {}
    spx = market.get("spx") or {}
    ixic = market.get("ixic") or {}
    breadth = market.get("breadth") or {}
    return {
        "generated_at_hkt": clean_snapshot.get("generated_at_hkt"),
        "as_of_date": clean_snapshot.get("as_of_date"),
        "universe_stats": clean_snapshot.get("universe_stats") or {},
        "market": {
            "oneil_status": market.get("oneil_status"),
            "minervini_status": market.get("minervini_status"),
            "is_split": bool(market.get("is_split")),
            "split_reason": market.get("split_reason"),
            "spx": {"dist_days": spx.get("dist_days")},
            "ixic": {"dist_days": ixic.get("dist_days")},
            "breadth": {"pct_stage2": breadth.get("pct_stage2")},
        },
        "main_list": [_trim_stock_for_ui(s) for s in (clean_snapshot.get("main_list") or [])],
        "near_miss_watch": [_trim_stock_for_ui(s) for s in (clean_snapshot.get("near_miss_watch") or [])],
        "disclaimer": clean_snapshot.get("disclaimer"),
    }


def render_html(snapshot: dict[str, Any]) -> str:
    clean_snapshot = _sanitize_json(snapshot)
    ui_snapshot = _prepare_ui_snapshot(clean_snapshot)
    safe_json = json.dumps(ui_snapshot, separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    market = clean_snapshot.get("market") or {}
    spx = market.get("spx") or {}
    ixic = market.get("ixic") or {}
    breadth = market.get("breadth") or {}
    stats = clean_snapshot.get("universe_stats") or {}
    main_list = clean_snapshot.get("main_list") or []
    near_list = clean_snapshot.get("near_miss_watch") or []
    disclaimer = escape(str(clean_snapshot.get("disclaimer") or "Screening tool only — not investment advice"))
    hkt_time = escape(str(clean_snapshot.get("generated_at_hkt") or clean_snapshot.get("as_of_date") or "—"))

    info_attempted, info_succeeded, info_cov_pct = _compute_info_coverage(clean_snapshot)
    degraded_banner = ""
    if info_attempted > 0 and info_cov_pct < 50.0:
        degraded_banner = (
            '<div id="degradation-banner" class="degraded-banner" role="alert">'
            '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#F59E0B" stroke-width="2" aria-hidden="true">'
            '<path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/>'
            '<path d="M12 9v4M12 17h.01"/></svg>'
            f'<span><strong>Degraded metadata (.info {info_succeeded}/{info_attempted}, {info_cov_pct:.0f}%):</strong> '
            "Institutional (I), Float (S), Sector, Market Cap, and Earnings warnings may be incomplete. "
            "Scores remain on /100 without rescaling.</span>"
            "</div>"
        )

    empty_ssr = ""
    if not main_list:
        empty_ssr = (
            '<div class="empty-card">'
            "<strong>No stocks pass all 8 Trend Template rules today.</strong>"
            "<p>Check the Near-Miss Watch below or review Market Status before taking action.</p>"
            "</div>"
        )

    favicon_uri = (
        "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
        "%3Crect width='32' height='32' rx='8' fill='%23020617'/%3E"
        "%3Cpath d='M6 22l6-7 5 4 9-11' fill='none' stroke='%2322C55E' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/%3E"
        "%3C/svg%3E"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="theme-color" content="#020617">
<link rel="icon" type="image/svg+xml" href="{favicon_uri}">
<title>US Growth Screener — Minervini SEPA + O'Neil CAN SLIM</title>
<style>
:root {{
  color-scheme: dark;
  --bg: #020617;
  --card: #0E1223;
  --surface: #1A1E2F;
  --border: #334155;
  --text: #F8FAFC;
  --muted: #94A3B8;
  --bull: #22C55E;
  --bear: #EF4444;
  --minervini: #38BDF8;
  --oneil: #F59E0B;
  --split: #F97316;
  --font-sans: 'Fira Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
  --font-mono: 'Fira Code', ui-monospace, 'SFMono-Regular', Menlo, monospace;
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--font-sans);
  font-size: 15px;
  line-height: 1.45;
  overflow-x: hidden;
  overscroll-behavior: contain;
  -webkit-font-smoothing: antialiased;
}}
.mono {{ font-family: var(--font-mono); font-variant-numeric: tabular-nums; }}
.app {{
  max-width: 480px;
  margin: 0 auto;
  padding: max(14px, env(safe-area-inset-top)) max(12px, env(safe-area-inset-right)) max(28px, env(safe-area-inset-bottom)) max(12px, env(safe-area-inset-left));
}}
button, select, input {{
  font-family: inherit;
  color: inherit;
}}
button, select {{ cursor: pointer; }}
button:focus-visible, select:focus-visible, input:focus-visible, summary:focus-visible {{
  outline: 2px solid var(--minervini);
  outline-offset: 2px;
}}
.topbar {{
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 12px;
}}
.title {{
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.02em;
}}
.subtitle {{
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--muted);
}}
.icon-btn {{
  min-width: 44px;
  min-height: 44px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--card);
  color: var(--text);
  font-size: 15px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}}
.degraded-banner {{
  margin-bottom: 12px;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(245, 158, 11, 0.12);
  border: 1px solid rgba(245, 158, 11, 0.5);
  font-size: 12px;
  color: #FDE68A;
  display: flex;
  gap: 8px;
  align-items: flex-start;
}}
.degraded-banner svg {{ flex-shrink: 0; margin-top: 2px; }}
.market-card {{
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 12px;
  margin-bottom: 12px;
}}
.market-head {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}}
.section-label {{
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted);
}}
.market-grid {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}}
.m-box {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 8px 10px;
}}
.m-label {{ font-size: 11px; color: var(--muted); display: block; }}
.m-val {{ font-size: 13px; font-weight: 700; margin-top: 2px; display: block; }}
.m-sub {{ font-size: 11px; color: var(--muted); margin-top: 2px; display: block; }}
.split-banner {{
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: 10px;
  background: rgba(249, 115, 22, 0.12);
  border: 1px solid rgba(249, 115, 22, 0.45);
  font-size: 12px;
  color: #FED7AA;
  display: flex;
  gap: 6px;
  align-items: flex-start;
}}
.controls {{
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 12px;
}}
.search-input {{
  width: 100%;
  min-height: 44px;
  padding: 0 12px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--card);
  color: var(--text);
  font-size: 16px;
}}
.search-input::placeholder {{ color: var(--muted); }}
.pill-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.pill {{
  min-height: 44px;
  min-width: 44px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--card);
  color: var(--muted);
  font-size: 13px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  transition: background 150ms ease, border-color 150ms ease, color 150ms ease;
}}
.pill.active {{
  background: var(--surface);
  border-color: var(--minervini);
  color: var(--text);
}}
.sort-row {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}}
.sort-select {{
  min-height: 44px;
  min-width: 150px;
  padding: 0 12px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--card);
  color: var(--text);
  font-size: 13px;
}}
.list {{
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.stock-card {{
  width: 100%;
  text-align: left;
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 12px;
  min-height: 44px;
  transition: border-color 150ms ease, background 150ms ease;
}}
.stock-card:active {{ background: var(--surface); }}
.more-btn {{
  width: 100%;
  min-height: 44px;
  border-radius: 12px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  font-size: 13px;
  font-weight: 700;
}}
.card-top {{
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
}}
.ticker {{
  font-size: 17px;
  font-weight: 700;
  letter-spacing: 0.02em;
}}
.meta {{
  font-size: 12px;
  color: var(--muted);
  margin-top: 1px;
}}
.price-row {{
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
  margin-top: 8px;
}}
.price {{ font-size: 17px; font-weight: 700; }}
.chg {{ font-size: 13px; font-weight: 600; margin-left: 6px; }}
.bull {{ color: var(--bull); }}
.bear {{ color: var(--bear); }}
.warn {{ color: var(--oneil); }}
.split-txt {{ color: var(--split); }}
.badges {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}}
.tag {{
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.03em;
  border: 1px solid var(--border);
  background: var(--surface);
}}
.tag-both {{ border-color: rgba(34, 197, 94, 0.5); color: #86EFAC; background: rgba(34, 197, 94, 0.12); }}
.tag-min {{ border-color: rgba(56, 189, 248, 0.5); color: #7DD3FC; background: rgba(56, 189, 248, 0.12); }}
.tag-oneil {{ border-color: rgba(245, 158, 11, 0.5); color: #FCD34D; background: rgba(245, 158, 11, 0.12); }}
.tag-split {{ border-color: rgba(249, 115, 22, 0.55); color: #FDBA74; background: rgba(249, 115, 22, 0.15); }}
.tag-code33 {{ border-color: rgba(34, 197, 94, 0.45); color: #4ADE80; }}
.tag-new {{ border-color: rgba(56, 189, 248, 0.5); color: #38BDF8; }}
.tag-earn {{ border-color: rgba(239, 68, 68, 0.5); color: #FCA5A5; background: rgba(239, 68, 68, 0.12); }}
.bars {{
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
}}
.bar-row {{
  display: grid;
  grid-template-columns: 78px 1fr 34px;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}}
.bar-track {{
  height: 7px;
  border-radius: 999px;
  background: var(--surface);
  overflow: hidden;
}}
.bar-fill {{ height: 100%; border-radius: 999px; }}
.bar-min {{ background: var(--minervini); }}
.bar-oneil {{ background: var(--oneil); }}
.split-note {{
  margin-top: 8px;
  font-size: 12px;
  color: #FDBA74;
}}
.near-box {{
  margin-top: 14px;
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 4px 12px;
}}
.near-summary {{
  min-height: 44px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  font-weight: 700;
  color: var(--muted);
  list-style: none;
  cursor: pointer;
}}
.near-list {{
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 10px;
}}
.empty-card {{
  background: var(--card);
  border: 1px dashed var(--border);
  border-radius: 14px;
  padding: 20px 14px;
  text-align: center;
  color: var(--muted);
}}
.empty-card strong {{ color: var(--text); display: block; margin-bottom: 4px; }}
.footer {{
  margin-top: 20px;
  text-align: center;
  font-size: 12px;
  color: var(--muted);
}}
.sheet-backdrop {{
  position: fixed;
  inset: 0;
  background: rgba(2, 6, 23, 0.78);
  display: none;
  align-items: flex-end;
  justify-content: center;
  z-index: 50;
}}
.sheet-backdrop.open {{ display: flex; }}
.sheet {{
  width: 100%;
  max-width: 480px;
  max-height: 88vh;
  overflow-y: auto;
  background: var(--card);
  border-top: 1px solid var(--border);
  border-radius: 18px 18px 0 0;
  padding: 14px 14px max(24px, env(safe-area-inset-bottom));
  overscroll-behavior: contain;
}}
.sheet-head {{
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 10px;
}}
.close-btn {{
  min-width: 44px;
  min-height: 44px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--surface);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}}
.sheet-sec {{
  margin-top: 14px;
}}
.sheet-sec h3 {{
  margin: 0 0 8px;
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.07em;
  color: var(--muted);
}}
.check-item {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 8px;
  background: var(--surface);
  margin-bottom: 6px;
  font-size: 12px;
}}
.legend-item {{
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--surface);
  margin-bottom: 8px;
  font-size: 13px;
}}
.legend-item strong {{
  color: var(--text);
  display: block;
  margin-bottom: 2px;
}}
.table-wrap {{
  width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}}
.q-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 11px;
}}
.q-table th, .q-table td {{
  padding: 6px 4px;
  border-bottom: 1px solid var(--border);
  text-align: right;
}}
.q-table th:first-child, .q-table td:first-child {{ text-align: left; white-space: nowrap; }}
.q-table th {{ color: var(--muted); font-weight: 600; }}
@media (prefers-reduced-motion: reduce) {{
  * {{ transition: none !important; }}
}}
</style>
</head>
<body>
<div class="app">
  <header class="topbar">
    <div>
      <h1 class="title">US GROWTH SCREENER</h1>
      <p class="subtitle mono">{hkt_time} &middot; {int(stats.get("scanned") or 0)} scanned &middot; {int(stats.get("passed_stage2") or 0)} Stage 2 &middot; {int(stats.get("failed_downloads") or 0)} failed</p>
    </div>
    <button id="legend-btn" class="icon-btn mono" type="button" aria-label="Open metrics legend">?</button>
  </header>

  {degraded_banner}

  <section id="market-banner" class="market-card" aria-label="Market Status">
    <div class="market-head">
      <span class="section-label">Market Direction (M)</span>
      <span id="market-split-pill"></span>
    </div>
    <div class="market-grid">
      <div class="m-box">
        <span class="m-label">O'Neil Market Pulse</span>
        <span id="m-oneil" class="m-val">{escape(str(market.get("oneil_status") or "—"))}</span>
        <span id="m-dist" class="m-sub mono">S&amp;P {escape(str(spx.get("dist_days") if spx.get("dist_days") is not None else "—"))}d &middot; NDQ {escape(str(ixic.get("dist_days") if ixic.get("dist_days") is not None else "—"))}d</span>
      </div>
      <div class="m-box">
        <span class="m-label">Minervini Stage &amp; Breadth</span>
        <span id="m-minervini" class="m-val">{escape(str(market.get("minervini_status") or "—"))}</span>
        <span id="m-breadth" class="m-sub mono">{escape(str(breadth.get("pct_stage2") if breadth.get("pct_stage2") is not None else "—"))}% in Stage 2</span>
      </div>
    </div>
    <div id="market-split-note"></div>
  </section>

  <section class="controls" aria-label="Filter and sort">
    <input id="ticker-search" class="search-input" type="search" placeholder="Search ticker or company..." aria-label="Search ticker or company" autocomplete="off">
    <div id="filter-pills" class="pill-row"></div>
    <div class="sort-row">
      <span id="result-count" class="subtitle mono"></span>
      <select id="sort-select" class="sort-select" aria-label="Sort stocks">
        <option value="dual">Sort: Dual Best</option>
        <option value="minervini">Sort: Minervini</option>
        <option value="oneil">Sort: O'Neil</option>
        <option value="rs">Sort: RS (est.)</option>
      </select>
    </div>
  </section>

  <main id="main-list" class="list">{empty_ssr}</main>

  <details id="near-miss-box" class="near-box">
    <summary class="near-summary">
      <span id="near-summary-label">Near-Miss Watch (7/8 rules &middot; {len(near_list)})</span>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
    </summary>
    <div id="near-list" class="near-list"></div>
  </details>

  <footer class="footer">{disclaimer}</footer>
</div>

<div id="detail-backdrop" class="sheet-backdrop" role="dialog" aria-modal="true" aria-labelledby="sheet-title">
  <div class="sheet">
    <div class="sheet-head">
      <div>
        <h2 id="sheet-title" class="title mono"></h2>
        <p id="sheet-sub" class="subtitle"></p>
      </div>
      <button id="sheet-close" class="close-btn" type="button" aria-label="Close detail sheet">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <div id="sheet-body"></div>
  </div>
</div>

<div id="legend-backdrop" class="sheet-backdrop" role="dialog" aria-modal="true" aria-labelledby="legend-title">
  <div class="sheet">
    <div class="sheet-head">
      <div>
        <h2 id="legend-title" class="title">Metrics Legend</h2>
        <p class="subtitle">Definitions for badges, markers, and data notes</p>
      </div>
      <button id="legend-close" class="close-btn" type="button" aria-label="Close legend">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <div class="sheet-sec">
      <div class="legend-item"><strong class="mono">RS (est.)</strong><span>Estimated 1–99 relative strength percentile computed from weighted 3/6/9/12-month price returns across scanned liquid stocks.</span></div>
      <div class="legend-item"><strong class="mono">(T)</strong><span>Turnaround quarter: prior-year EPS was negative and current quarter turned positive. Percentage uses |prior EPS| in the denominator.</span></div>
      <div class="legend-item"><strong class="mono">Manual check</strong><span>Qualitative CAN SLIM &lsquo;N&rsquo; catalyst check (new product, leadership, or industry change) that requires human verification beyond price highs.</span></div>
      <div class="legend-item"><strong class="mono">[UNVERIFIED — Phase 2]</strong><span>Sector relative strength delta is not computed in Phase 1; the L score reflects stock RS (est.) only without sector bonus points.</span></div>
      <div class="legend-item"><strong class="mono">Inst. % (snapshot)</strong><span>Current institutional ownership snapshot (not multi-quarter change). Target zone is 20%–85%.</span></div>
    </div>
  </div>
</div>

<script id="screener-data" type="application/json">{safe_json}</script>
<script>
(function() {{
  const data = JSON.parse(document.getElementById("screener-data").textContent);
  const esc = (v) => String(v == null ? "—" : v)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const fmtNum = (v, suffix) => (v == null || Number.isNaN(Number(v))) ? "—" : Number(v).toFixed(1) + (suffix || "");
  const fmtMoney = (v) => (v == null || Number.isNaN(Number(v))) ? "—" : (Math.abs(v) >= 1e9 ? (v / 1e9).toFixed(2) + "B" : (Math.abs(v) >= 1e6 ? (v / 1e6).toFixed(1) + "M" : Number(v).toFixed(2)));

  const CHECK_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#22C55E" stroke-width="2.5" aria-hidden="true"><path d="M20 6L9 17l-5-5"/></svg>';
  const CROSS_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#EF4444" stroke-width="2.5" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>';
  const SPLIT_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#F97316" stroke-width="2" aria-hidden="true"><path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/><path d="M12 9v4M12 17h.01"/></svg>';

  const BATCH_SIZE = 40;

  // Market Status styling
  const m = data.market || {{}};
  const oneilEl = document.getElementById("m-oneil");
  const minEl = document.getElementById("m-minervini");
  if (m.oneil_status === "Confirmed Uptrend") oneilEl.classList.add("bull");
  else if (m.oneil_status === "Uptrend Under Pressure") oneilEl.classList.add("warn");
  else if (m.oneil_status) oneilEl.classList.add("bear");

  if (m.minervini_status === "Risk-On") minEl.classList.add("bull");
  else if (m.minervini_status === "Selective") minEl.classList.add("warn");
  else if (m.minervini_status) minEl.classList.add("bear");

  if (m.is_split) {{
    document.getElementById("market-split-pill").innerHTML = '<span class="tag tag-split">' + SPLIT_SVG + ' SPLIT</span>';
    document.getElementById("market-split-note").innerHTML = '<div class="split-banner">' + SPLIT_SVG + '<span>' + esc(m.split_reason) + '</span></div>';
  }}

  const mainList = data.main_list || [];
  const nearList = data.near_miss_watch || [];
  let activeFilter = "all";
  let activeSort = "dual";
  let searchQuery = "";
  let mainVisibleCount = BATCH_SIZE;
  let nearVisibleCount = BATCH_SIZE;
  let nearRenderedOnce = false;

  const FILTERS = [
    ["all", "All", (s) => true],
    ["both", "Both", (s) => s.badge === "Both Recommend"],
    ["minervini", "Minervini", (s) => s.badge === "Minervini Pick" || s.badge === "Both Recommend"],
    ["oneil", "O'Neil", (s) => s.badge === "O'Neil Pick" || s.badge === "Both Recommend"],
    ["split", "Split", (s) => !!s.is_split],
    ["new", "New", (s) => !!s.is_new_today],
    ["code33", "Code 33", (s) => !!s.code_33],
  ];

  function matchesSearch(s) {{
    if (!searchQuery) return true;
    const t = String(s.ticker || "").toLowerCase();
    const n = String(s.name || "").toLowerCase();
    return t.includes(searchQuery) || n.includes(searchQuery);
  }}

  function renderFilters() {{
    const host = document.getElementById("filter-pills");
    const searchedMain = mainList.filter(matchesSearch);
    host.innerHTML = FILTERS.map(([key, label, pred]) => {{
      const count = searchedMain.filter(pred).length;
      const cls = key === activeFilter ? "pill active" : "pill";
      return '<button type="button" class="' + cls + '" data-filter="' + key + '">' + esc(label) + ' <span class="mono">' + count + '</span></button>';
    }}).join("");
  }}

  function badgeClass(b) {{
    if (b === "Both Recommend") return "tag tag-both";
    if (b === "Minervini Pick") return "tag tag-min";
    if (b === "O'Neil Pick") return "tag tag-oneil";
    return "tag";
  }}

  function cardHtml(s, idx, isNear) {{
    const chg = Number(s.daily_change_pct || 0);
    const chgCls = chg >= 0 ? "bull" : "bear";
    const chgSign = chg >= 0 ? "+" : "";
    const dayTag = s.is_new_today
      ? '<span class="tag tag-new">NEW &middot; 1d</span>'
      : (s.days_on_list > 0 ? '<span class="tag mono">Day ' + esc(s.days_on_list) + '</span>' : "");
    const c33Tag = s.code_33 ? '<span class="tag tag-code33">CODE 33</span>' : "";
    const splitTag = s.is_split ? '<span class="tag tag-split">' + SPLIT_SVG + ' SPLIT</span>' : "";
    const earnTag = s.earnings_warning_days != null
      ? '<span class="tag tag-earn">Earnings in ' + esc(s.earnings_warning_days) + 'd</span>' : "";
    const missedRule = isNear && s.trend_template && Array.isArray(s.trend_template.rules)
      ? s.trend_template.rules.find((r) => !r.passed) : null;
    const missHtml = missedRule
      ? '<div class="split-note">Missed: ' + esc(missedRule.label) + ' (' + esc(missedRule.detail) + ')</div>' : "";
    const splitNote = !isNear && s.is_split && s.split_reason
      ? '<div class="split-note">' + esc(s.split_reason) + '</div>' : "";

    return '<button type="button" class="stock-card" data-list="' + (isNear ? "near" : "main") + '" data-idx="' + idx + '">' +
      '<div class="card-top">' +
        '<div><div class="ticker mono">' + esc(s.ticker) + '</div><div class="meta">' + esc(s.sector || s.exchange) + '</div></div>' +
        dayTag +
      '</div>' +
      '<div class="price-row">' +
        '<div><span class="price mono">$' + Number(s.close || 0).toFixed(2) + '</span><span class="chg mono ' + chgCls + '">' + chgSign + chg.toFixed(2) + '%</span></div>' +
        '<span class="tag mono">RS (est.) ' + esc(s.rs_est) + '</span>' +
      '</div>' +
      '<div class="badges">' +
        '<span class="' + badgeClass(s.badge) + '">' + esc(s.badge) + '</span>' +
        c33Tag + splitTag + earnTag +
      '</div>' +
      '<div class="bars">' +
        '<div class="bar-row"><span>Minervini</span><div class="bar-track"><div class="bar-fill bar-min" style="width:' + Math.max(0, Math.min(100, s.minervini_score || 0)) + '%"></div></div><span class="mono">' + esc(s.minervini_score) + '</span></div>' +
        '<div class="bar-row"><span>O\\'Neil</span><div class="bar-track"><div class="bar-fill bar-oneil" style="width:' + Math.max(0, Math.min(100, s.oneil_score || 0)) + '%"></div></div><span class="mono">' + esc(s.oneil_score) + '</span></div>' +
      '</div>' +
      splitNote + missHtml +
    '</button>';
  }}

  function sortItems(items) {{
    items.sort((a, b) => {{
      const x = a.item, y = b.item;
      if (activeSort === "minervini") return (y.minervini_score || 0) - (x.minervini_score || 0);
      if (activeSort === "oneil") return (y.oneil_score || 0) - (x.oneil_score || 0);
      if (activeSort === "rs") return (y.rs_est || 0) - (x.rs_est || 0);
      return Math.max(y.minervini_score || 0, y.oneil_score || 0) - Math.max(x.minervini_score || 0, x.oneil_score || 0);
    }});
    return items;
  }}

  function renderMainCards() {{
    const pred = (FILTERS.find((f) => f[0] === activeFilter) || FILTERS[0])[2];
    const filtered = sortItems(
      mainList.map((item, origIdx) => ({{item, origIdx}})).filter((x) => matchesSearch(x.item) && pred(x.item))
    );
    const visible = filtered.slice(0, mainVisibleCount);
    const remaining = filtered.length - visible.length;

    document.getElementById("result-count").textContent = filtered.length + " shown";
    const mainEl = document.getElementById("main-list");
    if (!mainList.length) {{
      mainEl.innerHTML = '<div class="empty-card"><strong>No stocks pass all 8 Trend Template rules today.</strong><p>Check the Near-Miss Watch below or review Market Status before taking action.</p></div>';
    }} else if (!filtered.length) {{
      mainEl.innerHTML = '<div class="empty-card"><strong>No stocks match this filter.</strong><p>Try clearing search or switching back to All.</p></div>';
    }} else {{
      const moreHtml = remaining > 0
        ? '<button id="main-more-btn" type="button" class="more-btn">Show more (' + remaining + ' remaining)</button>'
        : "";
      mainEl.innerHTML = visible.map((x) => cardHtml(x.item, x.origIdx, false)).join("") + moreHtml;
    }}
  }}

  function renderNearCards() {{
    const filteredNear = nearList
      .map((item, origIdx) => ({{item, origIdx}}))
      .filter((x) => matchesSearch(x.item));
    document.getElementById("near-summary-label").textContent = "Near-Miss Watch (7/8 rules · " + filteredNear.length + ")";
    const nearBox = document.getElementById("near-miss-box");
    const nearEl = document.getElementById("near-list");
    if (!nearBox.open && !nearRenderedOnce) {{
      return;
    }}
    nearRenderedOnce = true;
    if (!filteredNear.length) {{
      nearEl.innerHTML = '<div class="meta" style="padding:8px 0">No 7/8 near-miss stocks match.</div>';
      return;
    }}
    const visible = filteredNear.slice(0, nearVisibleCount);
    const remaining = filteredNear.length - visible.length;
    const moreHtml = remaining > 0
      ? '<button id="near-more-btn" type="button" class="more-btn">Show more (' + remaining + ' remaining)</button>'
      : "";
    nearEl.innerHTML = visible.map((x) => cardHtml(x.item, x.origIdx, true)).join("") + moreHtml;
  }}

  const mainListEl = document.getElementById("main-list");
  const nearListEl = document.getElementById("near-list");
  const nearBoxEl = document.getElementById("near-miss-box");
  const filterPillsEl = document.getElementById("filter-pills");

  filterPillsEl.addEventListener("click", (e) => {{
    const btn = e.target.closest("button[data-filter]");
    if (!btn) return;
    activeFilter = btn.getAttribute("data-filter");
    mainVisibleCount = BATCH_SIZE;
    renderFilters();
    renderMainCards();
  }});

  mainListEl.addEventListener("click", (e) => {{
    if (e.target.closest("#main-more-btn")) {{
      mainVisibleCount += BATCH_SIZE;
      renderMainCards();
      return;
    }}
    const card = e.target.closest(".stock-card");
    if (!card) return;
    const stock = mainList[Number(card.getAttribute("data-idx"))];
    if (stock) openSheet(stock);
  }});

  nearListEl.addEventListener("click", (e) => {{
    if (e.target.closest("#near-more-btn")) {{
      nearVisibleCount += BATCH_SIZE;
      renderNearCards();
      return;
    }}
    const card = e.target.closest(".stock-card");
    if (!card) return;
    const stock = nearList[Number(card.getAttribute("data-idx"))];
    if (stock) openSheet(stock);
  }});

  nearBoxEl.addEventListener("toggle", () => {{
    if (nearBoxEl.open) renderNearCards();
  }});

  const backdrop = document.getElementById("detail-backdrop");
  const legendBackdrop = document.getElementById("legend-backdrop");

  function syncBodyScroll() {{
    const anyOpen = backdrop.classList.contains("open") || legendBackdrop.classList.contains("open");
    document.body.style.overflow = anyOpen ? "hidden" : "";
  }}

  function openSheet(s) {{
    document.getElementById("sheet-title").textContent = s.ticker + " · $" + Number(s.close || 0).toFixed(2);
    const f = s.fundamentals || {{}};
    document.getElementById("sheet-sub").textContent = (s.name || s.ticker) + " · RS (est.) " + (s.rs_est ?? "—") + " · Source: " + (f.fundamental_source || "[UNVERIFIED]") + (f.as_of_period ? " (" + f.as_of_period + ")" : "");

    const ttRules = (s.trend_template && s.trend_template.rules) || [];
    const ttHtml = ttRules.map((r) =>
      '<div class="check-item"><span>' + (r.passed ? CHECK_SVG : CROSS_SVG) + ' ' + esc(r.label) + '</span><span class="mono">' + esc(r.detail) + '</span></div>'
    ).join("");

    const minBreakdown = s.minervini_breakdown || [];
    const minHtml = minBreakdown.map((b) =>
      '<div class="check-item"><span>' + esc(b.label) + '</span><span class="mono">' + esc(b.pts) + '/' + esc(b.max) + '</span></div>'
    ).join("");

    const letters = s.oneil_letters || {{}};
    const letterKeys = ["C", "A", "N", "S", "L", "I"];
    const canslimHtml = letterKeys.map((k) => {{
      const l = letters[k] || {{}};
      const extra = k === "N" ? (l.manual_check || "Manual check")
        : (k === "I" ? (l.value != null ? fmtNum(l.value, "%") : "—")
        : (k === "A" ? "ROE " + fmtNum(f.roe_pct, "%")
        : (k === "L" ? (l.sector_delta != null ? "Sector RS " + (l.sector_delta >= 0 ? "+" : "") + fmtNum(l.sector_delta, "") : "Sector RS: [UNVERIFIED — Phase 2]") : "")));
      return '<div class="check-item"><span><strong class="mono">' + k + '</strong> · ' + esc(l.label || k) + (extra ? ' <span class="meta">(' + esc(extra) + ')</span>' : '') + '</span><span class="mono">' + esc(l.pts) + '/' + esc(l.max) + '</span></div>';
    }}).join("");

    const qRows = (f.quarters || []).map((q) =>
      '<tr>' +
        '<td class="mono">' + esc(q.period_end) + '<br><span class="meta">' + esc(q.source) + '</span></td>' +
        '<td class="mono">' + (q.eps != null ? Number(q.eps).toFixed(2) : "—") + '</td>' +
        '<td class="mono">' + fmtNum(q.eps_yoy_pct, "%") + (q.turnaround ? " (T)" : "") + '</td>' +
        '<td class="mono">' + fmtMoney(q.revenue) + '</td>' +
        '<td class="mono">' + fmtNum(q.revenue_yoy_pct, "%") + '</td>' +
        '<td class="mono">' + fmtNum(q.net_margin_pct, "%") + '</td>' +
      '</tr>'
    ).join("");

    const qTable = qRows
      ? '<div class="table-wrap"><table class="q-table"><thead><tr><th>Period</th><th>EPS</th><th>EPS YoY</th><th>Sales</th><th>Sales YoY</th><th>Margin</th></tr></thead><tbody>' + qRows + '</tbody></table></div>'
      : '<div class="meta">No quarterly fundamental rows ([UNVERIFIED]).</div>';

    const annualRows = (f.annual_eps || []).map((a) =>
      '<tr>' +
        '<td class="mono">' + esc(a.fy) + '</td>' +
        '<td class="mono">' + (a.eps != null ? Number(a.eps).toFixed(2) : "—") + '</td>' +
        '<td class="mono">' + fmtNum(a.eps_yoy_pct, "%") + '</td>' +
      '</tr>'
    ).join("");
    const cagrLabel = f.annual_eps_3yr_cagr != null ? " (3-Yr CAGR " + fmtNum(f.annual_eps_3yr_cagr, "%") + ")" : "";
    const annualSection = annualRows
      ? '<div class="sheet-sec"><h3>Annual EPS' + esc(cagrLabel) + '</h3><div class="table-wrap"><table class="q-table"><thead><tr><th>FY</th><th>EPS</th><th>EPS YoY</th></tr></thead><tbody>' + annualRows + '</tbody></table></div></div>'
      : "";

    const minSection = minHtml
      ? '<div class="sheet-sec"><h3>Minervini SEPA (' + esc(s.minervini_score) + '/100)</h3>' + minHtml + '</div>'
      : "";

    document.getElementById("sheet-body").innerHTML =
      '<div class="sheet-sec"><h3>Trend Template (' + esc((s.trend_template || {{}}).passed_count) + '/8)</h3>' + ttHtml + '</div>' +
      minSection +
      '<div class="sheet-sec"><h3>O\\'Neil CAN SLIM (' + esc(s.oneil_score) + '/100)</h3>' + canslimHtml + '</div>' +
      '<div class="sheet-sec"><h3>Quarterly Fundamentals</h3>' + qTable + '</div>' +
      annualSection;

    backdrop.classList.add("open");
    syncBodyScroll();
  }}

  function closeSheet() {{
    backdrop.classList.remove("open");
    syncBodyScroll();
  }}

  function openLegend() {{
    legendBackdrop.classList.add("open");
    syncBodyScroll();
  }}

  function closeLegend() {{
    legendBackdrop.classList.remove("open");
    syncBodyScroll();
  }}

  document.getElementById("sheet-close").addEventListener("click", closeSheet);
  backdrop.addEventListener("click", (e) => {{ if (e.target === backdrop) closeSheet(); }});
  document.getElementById("legend-btn").addEventListener("click", openLegend);
  document.getElementById("legend-close").addEventListener("click", closeLegend);
  legendBackdrop.addEventListener("click", (e) => {{ if (e.target === legendBackdrop) closeLegend(); }});
  document.addEventListener("keydown", (e) => {{
    if (e.key === "Escape") {{
      closeSheet();
      closeLegend();
    }}
  }});
  document.getElementById("sort-select").addEventListener("change", (e) => {{
    activeSort = e.target.value;
    mainVisibleCount = BATCH_SIZE;
    renderMainCards();
  }});
  document.getElementById("ticker-search").addEventListener("input", (e) => {{
    searchQuery = String(e.target.value || "").trim().toLowerCase();
    mainVisibleCount = BATCH_SIZE;
    nearVisibleCount = BATCH_SIZE;
    renderFilters();
    renderMainCards();
    renderNearCards();
  }});

  renderFilters();
  renderMainCards();
}})();
</script>
</body>
</html>
"""


def build_site(input_json: Path, output_html: Path) -> None:
    snapshot = json.loads(input_json.read_text(encoding="utf-8"))
    html = render_html(snapshot)
    output_html.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_html.with_suffix(".tmp")
    tmp.write_text(html, encoding="utf-8")
    tmp.replace(output_html)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build self-contained mobile HTML screener.")
    parser.add_argument("--in", dest="input_json", type=Path, default=Path("data/latest.json"))
    parser.add_argument("--out", dest="output_html", type=Path, default=Path("site/index.html"))
    args = parser.parse_args(argv)
    build_site(args.input_json, args.output_html)
    print(f"Built {args.output_html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
