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
