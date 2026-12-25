from pathlib import Path
from screener.state import load_state, save_state, update_list_state


def test_new_returning_and_dropped_streaks():
    s0 = {}
    s1, meta1 = update_list_state(s0, ["NVDA", "PLTR"], "2026-12-14")
    assert meta1["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 1, "is_new_today": True}

    s2, meta2 = update_list_state(s1, ["NVDA", "CRWD"], "2026-12-15")
    assert meta2["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 2, "is_new_today": False}
    assert meta2["CRWD"] == {"first_seen": "2026-12-15", "days_on_list": 1, "is_new_today": True}
    assert "PLTR" not in s2["active"]

    # PLTR re-enters later -> streak resets to 1
    s3, meta3 = update_list_state(s2, ["NVDA", "PLTR"], "2026-12-16")
    assert meta3["PLTR"]["days_on_list"] == 1
    assert meta3["PLTR"]["is_new_today"] is True


def test_same_day_rerun_is_idempotent(tmp_path: Path):
    # Review Focus #5: re-running same as_of_date must NOT double increment days_on_list
    s1, meta1 = update_list_state({}, ["NVDA"], "2026-12-14")
    s2, meta2 = update_list_state(s1, ["NVDA", "MSFT"], "2026-12-15")
    assert meta2["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 2, "is_new_today": False}
    assert meta2["MSFT"] == {"first_seen": "2026-12-15", "days_on_list": 1, "is_new_today": True}

    s2_rerun, meta2_rerun = update_list_state(s2, ["NVDA", "MSFT"], "2026-12-15")
    assert meta2_rerun["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 2, "is_new_today": False}
    assert meta2_rerun["MSFT"] == {"first_seen": "2026-12-15", "days_on_list": 1, "is_new_today": True}

    p = tmp_path / "state.json"
    save_state(p, s2_rerun)
    assert load_state(p)["last_run_date"] == "2026-12-15"
    assert load_state(tmp_path / "missing.json") == {}


def test_failed_download_grace_period_preserves_streak():
    s1, meta1 = update_list_state({}, ["NVDA", "PLTR", "CRWD"], "2026-12-14")
    assert meta1["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 1, "is_new_today": True}

    # Day 2: NVDA fails to download (grace period), CRWD genuinely drops off
    s2, meta2 = update_list_state(s1, ["PLTR"], "2026-12-15", failed_downloads={"NVDA"})
    assert "NVDA" in s2["active"]
    assert s2["active"]["NVDA"] == {
        "first_seen": "2026-12-14",
        "days_on_list": 1,
        "is_new_today": False,
        "grace_days": 1,
    }
    assert "NVDA" not in meta2
    assert "CRWD" not in s2["active"]
    assert meta2["PLTR"] == {"first_seen": "2026-12-14", "days_on_list": 2, "is_new_today": False}

    # Day 3: NVDA downloads successfully and passes again -> days_on_list increments by +1 and grace_days clears
    s3, meta3 = update_list_state(s2, ["NVDA", "PLTR"], "2026-12-16", failed_downloads=set())
    assert meta3["NVDA"] == {"first_seen": "2026-12-14", "days_on_list": 2, "is_new_today": False}
    assert "grace_days" not in s3["active"]["NVDA"]
    assert meta3["PLTR"] == {"first_seen": "2026-12-14", "days_on_list": 3, "is_new_today": False}


def test_failed_download_grace_ttl_expires_after_two_days():
    s1, _ = update_list_state({}, ["ABSI"], "2026-12-14")
    # Day 2 fail -> grace_days=1
    s2, _ = update_list_state(s1, [], "2026-12-15", failed_downloads={"ABSI"})
    assert s2["active"]["ABSI"]["grace_days"] == 1
    # Day 2 same-day rerun -> idempotent grace_days=1
    s2_rerun, _ = update_list_state(s2, [], "2026-12-15", failed_downloads={"ABSI"})
    assert s2_rerun["active"]["ABSI"]["grace_days"] == 1
    # Day 3 fail -> grace_days=2 (still within TTL)
    s3, _ = update_list_state(s2_rerun, [], "2026-12-16", failed_downloads={"ABSI"})
    assert s3["active"]["ABSI"]["grace_days"] == 2
    # Day 4 fail -> exceeds max_grace_days=2, evicted from active
    s4, _ = update_list_state(s3, [], "2026-12-17", failed_downloads={"ABSI"})
    assert "ABSI" not in s4["active"]
    # Day 5 return -> streak resets to 1
    s5, meta5 = update_list_state(s4, ["ABSI"], "2026-12-18", failed_downloads=set())
    assert meta5["ABSI"] == {"first_seen": "2026-12-18", "days_on_list": 1, "is_new_today": True}
    assert "grace_days" not in s5["active"]["ABSI"]


