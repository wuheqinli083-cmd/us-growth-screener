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


def render_html(snapshot: dict[str, Any]) -> str:
    clean_snapshot = _sanitize_json(snapshot)
    safe_json = json.dumps(clean_snapshot, allow_nan=False).replace("</", "<\\/")
    market = clean_snapshot.get("market") or {}
    spx = market.get("spx") or {}
    ixic = market.get("ixic") or {}
    breadth = market.get("breadth") or {}
    stats = clean_snapshot.get("universe_stats") or {}
    main_list = clean_snapshot.get("main_list") or []
    near_list = clean_snapshot.get("near_miss_watch") or []
    disclaimer = escape(str(clean_snapshot.get("disclaimer") or "Screening tool only — not investment advice"))
    hkt_time = escape(str(clean_snapshot.get("generated_at_hkt") or clean_snapshot.get("as_of_date") or "—"))

    empty_ssr = ""
    if not main_list:
        empty_ssr = (
            '<div class="empty-card">'
            "<strong>No stocks pass all 8 Trend Template rules today.</strong>"
            "<p>Check the Near-Miss Watch below or review Market Status before taking action.</p>"
            "</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="theme-color" content="#020617">
<title>US Growth Screener — Minervini SEPA + O'Neil CAN SLIM</title>
<style>
:root {{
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
button, select {{
  font-family: inherit;
  color: inherit;
  cursor: pointer;
}}
button:focus-visible, select:focus-visible, summary:focus-visible {{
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
.q-table th:first-child, .q-table td:first-child {{ text-align: left; }}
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
    <span class="tag mono">RS (est.)</span>
  </header>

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
      <span>Near-Miss Watch (7/8 rules &middot; {len(near_list)})</span>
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

  const FILTERS = [
    ["all", "All", (s) => true],
    ["both", "Both", (s) => s.badge === "Both Recommend"],
    ["minervini", "Minervini", (s) => s.badge === "Minervini Pick" || s.badge === "Both Recommend"],
    ["oneil", "O'Neil", (s) => s.badge === "O'Neil Pick" || s.badge === "Both Recommend"],
    ["split", "Split", (s) => !!s.is_split],
    ["new", "New", (s) => !!s.is_new_today],
    ["code33", "Code 33", (s) => !!s.code_33],
  ];

  function renderFilters() {{
    const host = document.getElementById("filter-pills");
    host.innerHTML = FILTERS.map(([key, label, pred]) => {{
      const count = mainList.filter(pred).length;
      const cls = key === activeFilter ? "pill active" : "pill";
      return '<button type="button" class="' + cls + '" data-filter="' + key + '">' + esc(label) + ' <span class="mono">' + count + '</span></button>';
    }}).join("");
    host.querySelectorAll("button").forEach((btn) => {{
      btn.addEventListener("click", () => {{
        activeFilter = btn.getAttribute("data-filter");
        renderFilters();
        renderCards();
      }});
    }});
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
    const missHtml = isNear && s.trend_template && s.trend_template.failed_rules && s.trend_template.failed_rules.length
      ? '<div class="split-note">Missed: ' + esc(s.trend_template.failed_rules[0]) + '</div>' : "";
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

  function renderCards() {{
    const pred = (FILTERS.find((f) => f[0] === activeFilter) || FILTERS[0])[2];
    const filtered = mainList.map((item, origIdx) => ({{item, origIdx}})).filter((x) => pred(x.item));
    filtered.sort((a, b) => {{
      const x = a.item, y = b.item;
      if (activeSort === "minervini") return (y.minervini_score || 0) - (x.minervini_score || 0);
      if (activeSort === "oneil") return (y.oneil_score || 0) - (x.oneil_score || 0);
      if (activeSort === "rs") return (y.rs_est || 0) - (x.rs_est || 0);
      return Math.max(y.minervini_score || 0, y.oneil_score || 0) - Math.max(x.minervini_score || 0, x.oneil_score || 0);
    }});

    document.getElementById("result-count").textContent = filtered.length + " shown";
    const mainEl = document.getElementById("main-list");
    if (!mainList.length) {{
      mainEl.innerHTML = '<div class="empty-card"><strong>No stocks pass all 8 Trend Template rules today.</strong><p>Check the Near-Miss Watch below or review Market Status before taking action.</p></div>';
    }} else if (!filtered.length) {{
      mainEl.innerHTML = '<div class="empty-card"><strong>No stocks match this filter.</strong><p>Try switching back to All.</p></div>';
    }} else {{
      mainEl.innerHTML = filtered.map((x) => cardHtml(x.item, x.origIdx, false)).join("");
    }}

    const nearEl = document.getElementById("near-list");
    nearEl.innerHTML = nearList.length
      ? nearList.map((s, idx) => cardHtml(s, idx, true)).join("")
      : '<div class="meta" style="padding:8px 0">No 7/8 near-miss stocks today.</div>';

    document.querySelectorAll(".stock-card").forEach((btn) => {{
      btn.addEventListener("click", () => {{
        const listName = btn.getAttribute("data-list");
        const idx = Number(btn.getAttribute("data-idx"));
        const stock = listName === "near" ? nearList[idx] : mainList[idx];
        if (stock) openSheet(stock);
      }});
    }});
  }}

  const backdrop = document.getElementById("detail-backdrop");
  function openSheet(s) {{
    document.getElementById("sheet-title").textContent = s.ticker + " · $" + Number(s.close || 0).toFixed(2);
    const f = s.fundamentals || {{}};
    document.getElementById("sheet-sub").textContent = (s.name || s.ticker) + " · RS (est.) " + (s.rs_est ?? "—") + " · Source: " + (f.fundamental_source || "[UNVERIFIED]") + (f.as_of_period ? " (" + f.as_of_period + ")" : "");

    const ttRules = (s.trend_template && s.trend_template.rules) || [];
    const ttHtml = ttRules.map((r) =>
      '<div class="check-item"><span>' + (r.passed ? CHECK_SVG : CROSS_SVG) + ' ' + esc(r.label) + '</span><span class="mono">' + esc(r.detail) + '</span></div>'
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

    document.getElementById("sheet-body").innerHTML =
      '<div class="sheet-sec"><h3>Trend Template (' + esc((s.trend_template || {{}}).passed_count) + '/8)</h3>' + ttHtml + '</div>' +
      '<div class="sheet-sec"><h3>O\\'Neil CAN SLIM (' + esc(s.oneil_score) + '/100) · Minervini (' + esc(s.minervini_score) + '/100)</h3>' + canslimHtml + '</div>' +
      '<div class="sheet-sec"><h3>Quarterly Fundamentals</h3>' + qTable + '</div>';

    backdrop.classList.add("open");
  }}

  function closeSheet() {{ backdrop.classList.remove("open"); }}
  document.getElementById("sheet-close").addEventListener("click", closeSheet);
  backdrop.addEventListener("click", (e) => {{ if (e.target === backdrop) closeSheet(); }});
  document.addEventListener("keydown", (e) => {{ if (e.key === "Escape") closeSheet(); }});
  document.getElementById("sort-select").addEventListener("change", (e) => {{
    activeSort = e.target.value;
    renderCards();
  }});

  renderFilters();
  renderCards();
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
