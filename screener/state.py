from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def update_list_state(
    prev_state: dict[str, Any],
    today_tickers: list[str],
    as_of_date: str,
    failed_downloads: set[str] | list[str] | None = None,
    max_grace_days: int = 2,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    prev_date = prev_state.get("last_run_date")
    prev_active: dict[str, dict[str, Any]] = prev_state.get("active", {})
    same_day = prev_date == as_of_date
    failed_set = set(failed_downloads) if failed_downloads else set()

    new_active: dict[str, dict[str, Any]] = {}
    meta: dict[str, dict[str, Any]] = {}

    for t in today_tickers:
        if t in prev_active:
            old = prev_active[t]
            if same_day:
                entry = {
                    "first_seen": old["first_seen"],
                    "days_on_list": int(old["days_on_list"]),
                    "is_new_today": bool(old["is_new_today"]),
                }
            else:
                entry = {
                    "first_seen": old["first_seen"],
                    "days_on_list": int(old["days_on_list"]) + 1,
                    "is_new_today": False,
                }
        else:
            entry = {
                "first_seen": as_of_date,
                "days_on_list": 1,
                "is_new_today": True,
            }
        new_active[t] = entry
        meta[t] = dict(entry)

    # Bounded grace period: preserve active state strictly for failed downloads up to max_grace_days
    for t, old in prev_active.items():
        if t not in new_active and t in failed_set:
            prev_grace = int(old.get("grace_days", 0))
            next_grace = max(1, prev_grace) if same_day else prev_grace + 1
            if next_grace <= max_grace_days:
                new_active[t] = {
                    "first_seen": old["first_seen"],
                    "days_on_list": int(old["days_on_list"]),
                    "is_new_today": False,
                    "grace_days": next_grace,
                }

    new_state = {"last_run_date": as_of_date, "active": new_active}
    return new_state, meta
