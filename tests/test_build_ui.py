import json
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
        "pct_from_52w_high": 2.1,
        "pct_above_52w_low": 110.0,
        "minervini_score": 92,
        "oneil_score": 89,
        "badge": "Both Recommend",
        "code_33": True,
        "is_split": False,
        "split_reason": None,
        "earnings_warning_days": None,
        "is_new_today": True,
        "days_on_list": 1,
        "trend_template": {
            "passed_count": 8,
            "passed_all": True,
            "rules": [{"id": "R1", "label": "Price > SMA150 & SMA200", "passed": True, "detail": "$142.30"}],
            "failed_rules": [],
        },
        "minervini_breakdown": [{"label": "Stage 2 Trend & RS Velocity", "pts": 35, "max": 35}],
        "oneil_letters": {
            "C": {"pts": 25, "max": 25, "label": "Current Q EPS & Sales"},
            "A": {"pts": 25, "max": 25, "label": "Annual 3-Yr EPS & ROE >= 17%"},
            "N": {"pts": 10, "max": 10, "label": "New 52w High Proximity", "manual_check": "Manual check"},
            "S": {"pts": 13, "max": 15, "label": "Up/Down Vol & Float"},
            "L": {"pts": 15, "max": 15, "label": "RS (est.) & Industry Leader"},
            "I": {"pts": 10, "max": 10, "label": "Inst. % (snapshot)", "value": 65.0},
        },
        "fundamentals": {
            "quarters": [
                {
                    "period_end": "2026-09-30",
                    "form": "10-Q",
                    "eps": 0.89,
                    "eps_yoy_pct": 62.0,
                    "turnaround": False,
                    "revenue": 35e9,
                    "revenue_yoy_pct": 55.0,
                    "net_margin_pct": 52.0,
                    "source": "SEC EDGAR",
                }
            ],
            "fundamental_source": "SEC EDGAR",
            "as_of_period": "2026-09-30",
            "roe_pct": 35.0,
            "inst_ownership_pct": 65.0,
        },
    }
    return {
        "generated_at_utc": "2026-12-15T22:30:00Z",
        "generated_at_hkt": "2026-12-16 06:30 HKT",
        "as_of_date": "2026-12-15",
        "universe_stats": {"universe_total": 3200, "scanned": 1620, "passed_stage2": 1 if not empty else 0, "near_miss": 0},
        "market": {
            "oneil_status": "Confirmed Uptrend",
            "minervini_status": "Risk-On",
            "is_split": False,
            "split_reason": None,
            "spx": {"dist_days": 2},
            "ixic": {"dist_days": 1},
            "breadth": {"pct_stage2": 14.2},
        },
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
    in_json.write_text(json.dumps(_sample_snapshot(empty=True)))
    build_site(in_json, out_html)
    empty_html = out_html.read_text()
    assert "0 stocks pass all 8" in empty_html or "No stocks pass" in empty_html


def test_github_workflow_valid_yaml():
    wf = Path(".github/workflows/daily_screen.yml")
    assert wf.exists()
    parsed = yaml.safe_load(wf.read_text())
    assert "schedule" in parsed[True] or "schedule" in parsed.get("on", {})
    assert "timeout-minutes" in parsed["jobs"]["screen-and-deploy"]


def test_null_market_subfields_and_table_wrap_and_deploy_order():
    snap = _sample_snapshot(empty=False)
    snap["market"]["spx"] = None
    snap["market"]["ixic"] = None
    snap["market"]["breadth"] = None
    html = render_html(snap)
    assert "table-wrap" in html
    assert "overflow-x: auto" in html

    wf_text = Path(".github/workflows/daily_screen.yml").read_text()
    assert wf_text.index("Deploy to GitHub Pages") < wf_text.index("Commit updated data snapshot")
    assert "git pull --rebase" in wf_text
    assert "-X ours" not in wf_text
    assert "SEC_USER_AGENT" in wf_text


def test_failed_downloads_header_and_sector_rs_phase2_label():
    snap = _sample_snapshot(empty=False)
    snap["universe_stats"]["failed_downloads"] = 7
    snap["main_list"][0]["oneil_letters"]["L"] = {
        "pts": 10,
        "max": 15,
        "label": "RS (est.) & Industry Leader",
        "rs_est": 94,
        "sector_delta": None,
    }
    html = render_html(snap)
    assert "7 failed" in html
    assert "Sector RS: [UNVERIFIED — Phase 2]" in html


def test_inline_js_syntax_and_embedded_json_schema(tmp_path: Path):
    import re
    import subprocess

    snap = _sample_snapshot(empty=False)
    stock = snap["main_list"][0]
    stock["pct_from_52w_high"] = 2.1
    stock["price_source"] = "Yahoo Finance"
    stock["trend_template"]["passed_all"] = True
    stock["trend_template"]["meets_2013_low_30pct"] = True
    stock["trend_template"]["within_15pct_high"] = True
    stock["fundamentals"]["annual_eps"] = [{"fy": "2026", "period_end": "2026-09-30", "eps": 2.95, "eps_yoy_pct": 48.0}]
    stock["fundamentals"]["annual_eps_3yr_cagr"] = 41.2
    stock["fundamentals"]["market_cap"] = 3e12
    stock["fundamentals"]["float_shares"] = 2e10
    stock["fundamentals"]["days_to_earnings"] = 12
    snap["main_list"].append(
        {
            **stock,
            "ticker": "PLMR",
            "name": "Palomar Holdings",
            "minervini_score": 72,
            "oneil_score": 76,
            "badge": "O'Neil Pick",
            "is_split": False,
        }
    )

    html = render_html(snap)

    # (a) Extract executable inline <script> and validate syntax with node --check
    scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", html, re.S | re.I)
    exec_scripts = [body for attrs, body in scripts if "application/json" not in attrs.lower() and "src=" not in attrs.lower()]
    assert len(exec_scripts) == 1
    js_file = tmp_path / "inline.js"
    js_file.write_text(exec_scripts[0], encoding="utf-8")
    proc = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
    assert proc.returncode == 0, f"node --check failed: {proc.stderr}"

    # Verify PLMR ("O'Neil Pick") is included by the O'Neil filter predicate in runtime JS
    m_oneil = re.search(r'\["oneil",\s*"O\'Neil",\s*(\(s\)\s*=>[^\]]+)\]', exec_scripts[0])
    assert m_oneil is not None, "Could not find O'Neil filter predicate in inline JS"
    js_check = (
        f"const fn = ({m_oneil.group(1)});"
        'if (!fn({badge: "O\'Neil Pick"})) process.exit(3);'
        'if (!fn({badge: "Both Recommend"})) process.exit(4);'
        'if (fn({badge: "Minervini Pick"})) process.exit(5);'
    )
    proc_filter = subprocess.run(["node", "-e", js_check], capture_output=True, text=True)
    assert proc_filter.returncode == 0, f"O'Neil filter check failed: rc={proc_filter.returncode} {proc_filter.stderr}"

    # (b) Parse embedded <script id="screener-data"> JSON and validate trimmed schema
    m_data = re.search(r'<script id="screener-data" type="application/json">(.*?)</script>', html, re.S)
    assert m_data is not None
    embedded = json.loads(m_data.group(1))
    assert set(embedded.keys()) == {
        "generated_at_hkt", "as_of_date", "universe_stats", "market", "main_list", "near_miss_watch", "disclaimer"
    }
    nvda = embedded["main_list"][0]
    assert nvda["name"] == "NVIDIA</script> Corp"  # XSS-safe round-trip
    for removed in ("industry", "pct_from_52w_high", "pct_above_52w_low", "price_source", "price_as_of"):
        assert removed not in nvda
    assert "failed_rules" not in nvda["trend_template"]
    assert "passed_all" not in nvda["trend_template"]
    assert "meets_2013_low_30pct" not in nvda["trend_template"]
    assert "within_15pct_high" not in nvda["trend_template"]
    assert "form" not in nvda["fundamentals"]["quarters"][0]
    for removed_f in ("market_cap", "float_shares", "inst_ownership_pct", "days_to_earnings"):
        assert removed_f not in nvda["fundamentals"]
    assert nvda["minervini_breakdown"] == [{"label": "Stage 2 Trend & RS Velocity", "pts": 35, "max": 35}]
    assert nvda["fundamentals"]["annual_eps"] == [{"fy": "2026", "eps": 2.95, "eps_yoy_pct": 48.0}]
    assert nvda["fundamentals"]["annual_eps_3yr_cagr"] == 41.2
    assert embedded["main_list"][1]["badge"] == "O'Neil Pick"


def test_degradation_banner_and_mobile_ux_features():
    # Banner shown when explicit info_coverage_pct < 50
    snap_low = _sample_snapshot(empty=False)
    snap_low["universe_stats"].update({"info_attempted": 100, "info_succeeded": 12, "info_coverage_pct": 12.0})
    html_low = render_html(snap_low)
    assert 'id="degradation-banner"' in html_low
    assert "12/100" in html_low

    # Banner shown when legacy snapshot lacks info_attempted and metadata is missing
    snap_legacy = _sample_snapshot(empty=False)
    snap_legacy["main_list"][0]["sector"] = None
    snap_legacy["main_list"][0]["fundamentals"]["inst_ownership_pct"] = None
    html_legacy = render_html(snap_legacy)
    assert 'id="degradation-banner"' in html_legacy

    # Banner hidden when coverage >= 50 or empty
    snap_ok = _sample_snapshot(empty=False)
    snap_ok["universe_stats"].update({"info_attempted": 100, "info_succeeded": 88, "info_coverage_pct": 88.0})
    html_ok = render_html(snap_ok)
    assert 'id="degradation-banner"' not in html_ok
    assert 'id="degradation-banner"' not in render_html(_sample_snapshot(empty=True))

    # Mobile UX essentials
    assert 'rel="icon" type="image/svg+xml" href="data:image/svg+xml,' in html_ok
    assert 'id="ticker-search"' in html_ok
    assert 'id="legend-btn"' in html_ok
    assert 'id="legend-backdrop"' in html_ok
    assert "(T)" in html_ok
    assert "Manual check" in html_ok
    assert "[UNVERIFIED — Phase 2]" in html_ok
    assert "BATCH_SIZE = 40" in html_ok
    assert "Show more (" in html_ok
    assert 'document.body.style.overflow = anyOpen ? "hidden" : ""' in html_ok
    assert "color-scheme: dark;" in html_ok
    assert ".q-table th:first-child, .q-table td:first-child { text-align: left; white-space: nowrap; }" in html_ok
