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


def test_yf_quarterly_fallback_computes_yoy_and_turnaround():
    import pandas as pd

    # 7 quarters descending: Q0..Q2 compare against Q4..Q6 (1 year prior)
    dates = pd.to_datetime([
        "2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31",
        "2025-09-30", "2025-06-30", "2025-03-31",
    ])
    df = pd.DataFrame(
        {
            dates[0]: [140.0, 28.0, 0.40],   # vs Q4: rev +40%, eps turnaround (-0.20->0.40 = +300%), margin 20%
            dates[1]: [125.0, 20.0, 1.25],   # vs Q5: rev +25%, eps +25%, margin 16%
            dates[2]: [110.0, 13.2, 1.10],   # vs Q6: rev +10%, eps +10%, margin 12%
            dates[3]: [105.0, 10.5, 0.95],
            dates[4]: [100.0, 8.0, -0.20],
            dates[5]: [100.0, 8.0, 1.00],
            dates[6]: [100.0, 8.0, 1.00],
        },
        index=["Total Revenue", "Net Income", "Diluted EPS"],
    )
    merged = merge_yfinance_supplement(None, {}, yf_quarterly=df)
    qs = merged["quarters"]
    assert len(qs) == 7
    assert qs[0]["eps_yoy_pct"] == 300.0
    assert qs[0]["turnaround"] is True
    assert qs[0]["revenue_yoy_pct"] == 40.0
    assert qs[1]["eps_yoy_pct"] == 25.0
    assert qs[1]["revenue_yoy_pct"] == 25.0
    assert qs[2]["eps_yoy_pct"] == 10.0
    assert qs[2]["revenue_yoy_pct"] == 10.0
    assert qs[3]["eps_yoy_pct"] is None
    assert merged["latest_q_eps_yoy"] == 300.0
    assert merged["latest_q_sales_yoy"] == 40.0
    assert merged["eps_accelerating_3q"] is True
    assert merged["sales_accelerating_3q"] is True
    assert merged["margin_expanding_3q"] is True
    assert merged["code_33"] is True
    assert merged["fundamental_source"] == "Yahoo Finance"


def test_sec_shares_outstanding_market_cap_fallback():
    facts = {
        "facts": {
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {
                        "shares": [
                            {"end": "2026-10-29", "val": 1_000_000_000, "form": "10-Q", "filed": "2026-11-04"},
                        ]
                    }
                }
            },
            "us-gaap": {
                "CommonStockSharesOutstanding": {
                    "units": {
                        "shares": [
                            {"end": "2026-09-30", "val": 990_000_000, "form": "10-Q", "filed": "2026-11-04"},
                        ]
                    }
                }
            },
        }
    }
    sec = extract_sec_fundamentals(facts)
    assert sec["shares_outstanding"] == 1_000_000_000

    merged_fallback = merge_yfinance_supplement(sec, {}, close_price=125.50)
    assert merged_fallback["market_cap"] == 125_500_000_000.0

    # Prefer Yahoo marketCap when available
    merged_yf = merge_yfinance_supplement(sec, {"marketCap": 130_000_000_000.0}, close_price=125.50)
    assert merged_yf["market_cap"] == 130_000_000_000.0


def test_parse_yahoo_quote_page_html_extracts_metadata():
    import json
    from screener.fundamentals import _parse_yahoo_quote_page_html

    quote_summary_body = {
        "quoteSummary": {
            "result": [
                {
                    "summaryProfile": {"sector": "Technology", "industry": "Computer Hardware"},
                    "summaryDetail": {"marketCap": {"raw": 296318369792, "fmt": "296.32B"}},
                    "defaultKeyStatistics": {
                        "floatShares": {"raw": 1057442486},
                        "heldPercentInstitutions": {"raw": 0.7315},
                        "earningsQuarterlyGrowth": {"raw": 0.829},
                    },
                    "financialData": {
                        "revenueGrowth": {"raw": 0.585},
                        "returnOnEquity": {"raw": 0.3352},
                    },
                    "calendarEvents": {
                        "earnings": {"earningsDate": [{"raw": 1893456000, "fmt": "2030-01-01"}]}
                    },
                }
            ]
        }
    }
    quote_v7_body = {
        "quoteResponse": {
            "result": [
                {"symbol": "BTC-USD", "marketCap": {"raw": 9999}},
                {"symbol": "ANET", "marketCap": {"raw": 296318369792}, "earningsTimestampStart": {"raw": 1893456000}},
            ]
        }
    }
    html_fixture = (
        f'<script type="application/json" data-sveltekit-fetched '
        f'data-url="https://query1.finance.yahoo.com/v10/finance/quoteSummary/ANET?modules=summaryProfile">'
        f'{json.dumps({"body": json.dumps(quote_summary_body)})}</script>'
        f'<script type="application/json" data-sveltekit-fetched '
        f'data-url="https://query1.finance.yahoo.com/v7/finance/quote?symbols=ANET">'
        f'{json.dumps({"body": json.dumps(quote_v7_body)})}</script>'
    )
    parsed = _parse_yahoo_quote_page_html(html_fixture, ticker="ANET")
    assert parsed["sector"] == "Technology"
    assert parsed["industry"] == "Computer Hardware"
    assert parsed["marketCap"] == 296318369792
    assert parsed["floatShares"] == 1057442486
    assert parsed["heldPercentInstitutions"] == 0.7315
    assert parsed["earningsQuarterlyGrowth"] == 0.829
    assert parsed["revenueGrowth"] == 0.585
    assert parsed["returnOnEquity"] == 0.3352
    assert parsed["earningsTimestamp"] == 1893456000
    assert parsed["earningsTimestampStart"] == 1893456000


def test_fetch_company_fundamentals_resilience_and_fallbacks(monkeypatch):
    import screener.fundamentals as fund_mod

    sleeps = []
    monkeypatch.setattr(fund_mod.time, "sleep", lambda s: sleeps.append(s))

    # 1. Transient error retries then succeeds
    class TransientTicker:
        def __init__(self):
            self.calls = 0

        @property
        def info(self):
            self.calls += 1
            if self.calls == 1:
                raise ConnectionError("temporary reset")
            return {"sector": "Technology", "marketCap": 5e10, "heldPercentInstitutions": 0.6}

    t1 = TransientTicker()
    r1 = fund_mod.fetch_company_fundamentals("ANET", {}, yf_ticker_obj=t1, rate_limit_s=0, info_rate_limit_s=0)
    assert t1.calls == 2
    assert sleeps == [0.5]
    assert r1["sector"] == "Technology"
    assert r1["_info_meta"] == {"ok": True, "source": "yfinance_info", "error": None}

    # 2. 401 skips retries and falls back to SSR fetcher
    sleeps.clear()

    class BlockedTicker:
        def __init__(self):
            self.calls = 0

        @property
        def info(self):
            self.calls += 1
            raise RuntimeError("HTTP Error 401: Unauthorized Invalid Crumb")

    t2 = BlockedTicker()
    r2 = fund_mod.fetch_company_fundamentals(
        "ANET",
        {},
        yf_ticker_obj=t2,
        rate_limit_s=0,
        info_rate_limit_s=0,
        allow_ssr_fallback=True,
        ssr_fetcher=lambda sym: ({"sector": "Tech", "marketCap": 6e10, "floatShares": 1e9, "heldPercentInstitutions": 0.7}, None),
    )
    assert t2.calls == 1
    assert sleeps == []
    assert r2["sector"] == "Tech"
    assert r2["_info_meta"] == {"ok": True, "source": "yahoo_ssr", "error": None}

    # 3. fast_info populates marketCap when .info fails and SSR is disabled
    class FastInfoTicker:
        fast_info = {"marketCap": 42_000_000_000}

        @property
        def info(self):
            return {}

    r3 = fund_mod.fetch_company_fundamentals(
        "NVDA", {}, yf_ticker_obj=FastInfoTicker(), rate_limit_s=0, info_rate_limit_s=0, max_info_retries=0
    )
    assert r3["market_cap"] == 42_000_000_000.0
    assert r3["_info_meta"]["ok"] is True
    assert r3["_info_meta"]["source"] == "fast_info"

    # 4. Complete outage reports structured error instead of silent swallow
    class DeadTicker:
        @property
        def info(self):
            raise TimeoutError("timed out")

    r4 = fund_mod.fetch_company_fundamentals(
        "BAD", {}, yf_ticker_obj=DeadTicker(), rate_limit_s=0, info_rate_limit_s=0, max_info_retries=0
    )
    assert r4["_info_meta"] == {"ok": False, "source": "none", "error": "TimeoutError"}


def test_empty_sec_ifrs_falls_back_to_yahoo_and_preserves_shares():
    import pandas as pd

    dates = pd.to_datetime([
        "2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31",
        "2025-09-30", "2025-06-30", "2025-03-31",
    ])
    df = pd.DataFrame(
        {
            dates[0]: [140.0, 28.0, 1.40],   # rev +40%, eps +40%, margin 20%
            dates[1]: [125.0, 20.0, 1.25],   # rev +25%, eps +25%, margin 16%
            dates[2]: [110.0, 13.2, 1.10],   # rev +10%, eps +10%, margin 12%
            dates[3]: [105.0, 10.5, 0.95],
            dates[4]: [100.0, 8.0, 1.00],
            dates[5]: [100.0, 8.0, 1.00],
            dates[6]: [100.0, 8.0, 1.00],
        },
        index=["Total Revenue", "Net Income", "Diluted EPS"],
    )

    # 1. Extracted empty 20-F/IFRS companyfacts -> [UNVERIFIED] before merge, Yahoo Finance after merge
    empty_sec = extract_sec_fundamentals({"facts": {"ifrs-full": {}, "us-gaap": {}}})
    assert empty_sec["fundamental_source"] == "[UNVERIFIED]"
    assert empty_sec["as_of_period"] is None

    merged_ifrs = merge_yfinance_supplement(
        empty_sec,
        {"sector": "Healthcare", "marketCap": 2e10, "returnOnEquity": 0.22},
        yf_quarterly=df,
    )
    assert merged_ifrs["fundamental_source"] == "Yahoo Finance"
    assert merged_ifrs["as_of_period"] == "2026-09-30"
    assert merged_ifrs["latest_q_eps_yoy"] == 40.0
    assert merged_ifrs["latest_q_sales_yoy"] == 40.0
    assert merged_ifrs["code_33"] is True
    assert merged_ifrs["roe_pct"] == 22.0

    # 2. Literal empty dict sec_data + Yahoo quarterly/info data
    merged_dict = merge_yfinance_supplement(
        {},
        {"sector": "Industrials", "returnOnEquity": 0.19},
        yf_quarterly=df,
    )
    assert merged_dict["fundamental_source"] == "Yahoo Finance"
    assert merged_dict["as_of_period"] == "2026-09-30"
    assert merged_dict["latest_q_eps_yoy"] == 40.0
    assert merged_dict["latest_q_sales_yoy"] == 40.0
    assert merged_dict["roe_pct"] == 19.0

    # 3. Empty statements with shares_outstanding preserved for market_cap fallback
    merged_shares = merge_yfinance_supplement(
        {"shares_outstanding": 500_000_000},
        {"returnOnEquity": 0.18},
        yf_quarterly=None,
        close_price=20.0,
    )
    assert merged_shares["shares_outstanding"] == 500_000_000.0
    assert merged_shares["market_cap"] == 10_000_000_000.0
    assert merged_shares["roe_pct"] == 18.0
    assert merged_shares["fundamental_source"] == "Yahoo Finance"

    # 4. Metadata-only yf_info and no statements -> [UNVERIFIED] while preserving shares/market_cap fallback
    merged_unverified = merge_yfinance_supplement(
        {"shares_outstanding": 500_000_000},
        {"sector": "Industrials"},
        yf_quarterly=None,
        close_price=20.0,
    )
    assert merged_unverified["market_cap"] == 10_000_000_000.0
    assert merged_unverified["fundamental_source"] == "[UNVERIFIED]"
    assert merged_unverified["as_of_period"] is None


def test_annual_eps_3yr_cagr_requires_four_rows_and_positive_endpoints():
    def _make_annual(rows):
        return {
            "facts": {
                "us-gaap": {
                    "EarningsPerShareDiluted": {
                        "units": {
                            "USD/shares": [
                                _fact(f"{fy}-01-01", f"{fy}-12-31", val, form="10-K", fy=fy)
                                for fy, val in rows
                            ]
                        }
                    }
                }
            }
        }

    # 2-row annual EPS -> None
    out2 = extract_sec_fundamentals(_make_annual([(2024, 1.00), (2025, 1.50)]))
    assert len(out2["annual_eps"]) == 2
    assert out2["annual_eps_3yr_cagr"] is None

    # 3-row annual EPS -> None
    out3 = extract_sec_fundamentals(_make_annual([(2023, 1.00), (2024, 1.25), (2025, 1.5625)]))
    assert len(out3["annual_eps"]) == 3
    assert out3["annual_eps_3yr_cagr"] is None

    # 4-row annual EPS with positive endpoints -> true 3-year CAGR
    out4 = extract_sec_fundamentals(_make_annual([(2022, 1.00), (2023, 1.20), (2024, 1.44), (2025, 1.728)]))
    assert len(out4["annual_eps"]) == 4
    assert out4["annual_eps_3yr_cagr"] == 20.0

    # 4-row annual EPS with non-positive start or end -> None
    out4_neg_start = extract_sec_fundamentals(_make_annual([(2022, -0.50), (2023, 0.50), (2024, 1.00), (2025, 1.50)]))
    assert len(out4_neg_start["annual_eps"]) == 4
    assert out4_neg_start["annual_eps_3yr_cagr"] is None

    out4_neg_end = extract_sec_fundamentals(_make_annual([(2022, 1.00), (2023, 0.50), (2024, 0.10), (2025, -0.50)]))
    assert len(out4_neg_end["annual_eps"]) == 4
    assert out4_neg_end["annual_eps_3yr_cagr"] is None


def test_sec_roe_only_sets_as_of_period_from_ni_fy():
    facts = {
        "facts": {
            "us-gaap": {
                "NetIncomeLoss": {"units": {"USD": [_fact("2025-01-01", "2025-12-31", 50.0, "10-K")]}},
                "StockholdersEquity": {"units": {"USD": [{"end": "2025-12-31", "val": 250.0, "form": "10-K"}]}},
            }
        }
    }
    out = extract_sec_fundamentals(facts)
    assert out["roe_pct"] == 20.0
    assert out["fundamental_source"] == "SEC EDGAR"
    assert out["as_of_period"] == "2025-12-31"


