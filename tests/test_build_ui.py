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


