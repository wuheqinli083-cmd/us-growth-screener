from screener.fundamentals import (
    SEC_HEADERS,
    compute_yoy_growth,
    extract_sec_fundamentals,
    merge_yfinance_supplement,
)


def _fact(start, end, val, form="10-Q", fy=2026, filed="2026-03-01"):
    return {"start": start, "end": end, "val": val, "form": form, "fy": fy, "filed": filed}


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


def test_sec_user_agent_header_format():
    ua = SEC_HEADERS["User-Agent"]
    assert "@" in ua and "(" not in ua and "/" not in ua


def test_sec_user_agent_env_override(monkeypatch):
    from screener.fundamentals import _get_sec_headers

    monkeypatch.setenv("SEC_USER_AGENT", "CustomApp custom@example.com")
    assert _get_sec_headers()["User-Agent"] == "CustomApp custom@example.com"
    monkeypatch.setenv("SEC_USER_AGENT", "")
    assert _get_sec_headers()["User-Agent"] == SEC_HEADERS["User-Agent"]


def test_ignores_def14a_proxy_filings():
    facts = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            _fact("2025-01-01", "2025-09-30", 300.0, "10-Q", filed="2025-11-01"),
                            _fact("2025-01-01", "2025-12-31", 450.0, "10-K", filed="2026-02-17"),
                        ]
                    }
                },
                "NetIncomeLoss": {
                    "units": {
                        "USD": [
                            _fact("2025-01-01", "2025-09-30", 35.0, "10-Q", filed="2025-11-01"),
                            _fact("2025-01-01", "2025-12-31", 57.5, "10-K", filed="2026-02-17"),
                            _fact("2025-01-01", "2025-12-31", 0.057, "DEF 14A", filed="2026-04-16"),
                        ]
                    }
                },
                "StockholdersEquity": {
                    "units": {"USD": [{"end": "2025-12-31", "val": 250.0, "form": "10-K", "filed": "2026-02-17"}]}
                },
            }
        }
    }
    out = extract_sec_fundamentals(facts)
    assert round(out["quarters"][0]["net_margin_pct"], 1) == 15.0
    assert round(out["roe_pct"], 1) == 23.0


def test_derived_q4_uses_latest_restated_ytd():
    facts = {
        "facts": {
            "us-gaap": {
                "EarningsPerShareDiluted": {
                    "units": {
                        "USD/shares": [
                            _fact("2025-01-01", "2025-09-30", 2.00, "10-Q", filed="2025-11-01"),
                            _fact("2025-01-02", "2025-09-30", 2.25, "10-Q/A", filed="2026-02-01"),
                            _fact("2025-01-01", "2025-12-31", 3.55, "10-K", filed="2026-02-17"),
                        ]
                    }
                }
            }
        }
    }
    out = extract_sec_fundamentals(facts)
    assert round(out["quarters"][0]["eps"], 2) == 1.30


def test_shrinking_loss_not_positive_growth_or_code33():
    pct, turn = compute_yoy_growth(-0.40, -1.00)
    assert pct is None and turn is False
    facts = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            _fact("2024-01-01", "2024-03-31", 100),
                            _fact("2024-04-01", "2024-06-30", 100),
                            _fact("2024-07-01", "2024-09-30", 100),
                            _fact("2025-01-01", "2025-03-31", 110),
                            _fact("2025-04-01", "2025-06-30", 125),
                            _fact("2025-07-01", "2025-09-30", 150),
                        ]
                    }
                },
                "NetIncomeLoss": {
                    "units": {
                        "USD": [
                            _fact("2025-01-01", "2025-03-31", -22.0),  # -20%
                            _fact("2025-04-01", "2025-06-30", -18.75), # -15%
                            _fact("2025-07-01", "2025-09-30", -15.0),  # -10% (still losing money)
                        ]
                    }
                },
            }
        }
    }
    out = extract_sec_fundamentals(facts)
    assert out["code_33"] is False


def test_sec_negative_equity_not_overwritten_by_yahoo():
    sec_data = {
        "quarters": [{"period_end": "2025-12-31"}],
        "annual_eps": [],
        "code_33": False,
        "eps_accelerating_3q": False,
        "sales_accelerating_3q": False,
        "margin_expanding_3q": False,
        "latest_q_eps_yoy": None,
        "latest_q_sales_yoy": 20.0,
        "annual_eps_3yr_cagr": None,
        "annual_eps_consistent_3yr": False,
        "roe_pct": None,
        "fundamental_source": "SEC EDGAR",
        "as_of_period": "2025-12-31",
    }
    merged = merge_yfinance_supplement(sec_data, {"returnOnEquity": 0.45, "earningsQuarterlyGrowth": 0.90})
    assert merged["roe_pct"] is None
    assert merged["latest_q_eps_yoy"] is None
    assert merged["fundamental_source"] == "SEC EDGAR"

