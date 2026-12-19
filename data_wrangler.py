"""Convert cleaned usage records into daily app-level model features."""

import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from data_collector import HABIT_ACTIVITY_FIELDS, HABIT_ACTIVITY_FILE, RAW_DATA_LOCK, ROOT
from data_cleaner import CLEAN_FILE, normalize_application_name


DAILY_FILE = ROOT / "data" / "processed" / "daily_usage.csv"
DAILY_EXPORT_DIR = ROOT / "data" / "processed" / "daily_exports"
HABIT_ACTIVITY_PROCESSED_FILE = ROOT / "data" / "processed" / "habit_activities.csv"
DAILY_FIELDS = [
    "date", "application_name", "usage_duration", "access_frequency",
    "day_of_week", "previous_usage", "previous_frequency",
    "importance_level", "urgency_level", "usage_limit_minutes", "habit_name", "habit_target",
    "actual_activity", "time_of_access", "sleep_start", "sleep_end",
]


def load_cleaned(path=CLEAN_FILE):
    target = Path(path)
    if not target.exists():
        return []
    with target.open("r", newline="", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def prepare_daily_usage(records):
    grouped = defaultdict(list)
    for row in records:
        app = (row.get("application_name") or "").strip()
        day = (row.get("date") or "").strip()
        if app and day:
            grouped[(day, normalize_application_name(app))].append(row)

    daily = []
    for (day, _), rows in grouped.items():
        app = rows[0]["application_name"]
        known_frequencies = [
            int(row["access_frequency"]) for row in rows if row.get("access_frequency", "").strip()
        ]
        rated = [row for row in rows if row.get("importance_level") and row.get("urgency_level")]
        habit_rows = [row for row in rows if row.get("habit_name", "").strip()]
        times = sorted(row["time_of_access"] for row in rows if row.get("time_of_access"))
        daily.append({
            "date": day,
            "application_name": app,
            "usage_duration": f"{sum(float(row['usage_duration']) for row in rows):.6f}".rstrip("0").rstrip("."),
            "access_frequency": str(sum(known_frequencies)) if known_frequencies else "",
            "day_of_week": str(datetime.strptime(day, "%Y-%m-%d").weekday()),
            "previous_usage": "0",
            "previous_frequency": "0",
            "importance_level": rated[-1]["importance_level"] if rated else "",
            "urgency_level": rated[-1]["urgency_level"] if rated else "",
            "usage_limit_minutes": "",
            "habit_name": habit_rows[-1]["habit_name"] if habit_rows else "",
            "habit_target": habit_rows[-1].get("habit_target", "") if habit_rows else "",
            "actual_activity": f"{sum(float(row.get('actual_activity') or 0) for row in rows):.6f}".rstrip("0").rstrip("."),
            "time_of_access": times[0] if times else "",
            "sleep_start": next((row["sleep_start"] for row in rows if row.get("sleep_start")), ""),
            "sleep_end": next((row["sleep_end"] for row in rows if row.get("sleep_end")), ""),
        })

    daily.sort(key=lambda row: (row["date"], normalize_application_name(row["application_name"])))
    previous_by_app = {}
    for row in daily:
        app_key = normalize_application_name(row["application_name"])
        previous = previous_by_app.get(app_key)
        if previous:
            row["previous_usage"] = previous["usage_duration"]
            row["previous_frequency"] = previous["access_frequency"] or "0"
        previous_by_app[app_key] = row
    return daily


def write_daily_usage(records, destination=DAILY_FILE):
    daily = prepare_daily_usage(records)
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=DAILY_FIELDS)
        writer.writeheader()
        writer.writerows(daily)
    return daily


def recent_daily_usage(records, today=None, days=14):
    current_day = today or date.today()
    if isinstance(current_day, str):
        current_day = datetime.strptime(current_day, "%Y-%m-%d").date()
    cutoff = (current_day - timedelta(days=days - 1)).isoformat()
    end = current_day.isoformat()
    return [row for row in records if cutoff <= row["date"] <= end]


def write_recent_daily_exports(records, destination=DAILY_EXPORT_DIR, today=None, days=14):
    """Write observed daily rows only; never create records for empty days."""
    recent = recent_daily_usage(records, today=today, days=days)
    grouped = defaultdict(list)
    for row in recent:
        grouped[row["date"]].append(row)

    folder = Path(destination)
    folder.mkdir(parents=True, exist_ok=True)
    for day, rows in grouped.items():
        target = folder / f"screen_time_{day}.csv"
        with target.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=DAILY_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    return sorted(
        (folder / f"screen_time_{day}.csv" for day in grouped),
        reverse=True,
    )


def regression_features(record):
    day = datetime.strptime(record["date"], "%Y-%m-%d")
    return [
        float(record.get("previous_usage") or 0),
        float(record.get("previous_frequency") or 0),
        float(day.weekday()),
    ]


def make_regression_dataset(daily_records):
    return (
        [regression_features(record) for record in daily_records],
        [float(record["usage_duration"]) for record in daily_records],
    )


def load_habit_activities(path=HABIT_ACTIVITY_FILE):
    target = Path(path)
    if not target.exists():
        return []
    with RAW_DATA_LOCK:
        with target.open("r", newline="", encoding="utf-8-sig") as file:
            source_records = list(csv.DictReader(file))
    activities = []
    for row in source_records:
        try:
            datetime.strptime(row.get("date", ""), "%Y-%m-%d")
            duration = float(row.get("actual_activity", ""))
            time_value = datetime.strptime(row.get("habit_time", ""), "%H:%M").strftime("%H:%M")
        except (TypeError, ValueError):
            continue
        if duration <= 0 or not row.get("habit_name", "").strip():
            continue
        activities.append({
            "date": row["date"],
            "habit_name": row["habit_name"].strip(),
            "actual_activity": duration,
            "habit_time": time_value,
            "source": row.get("source", ""),
        })
    return activities


def write_habit_activities(records, destination=HABIT_ACTIVITY_PROCESSED_FILE):
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=HABIT_ACTIVITY_FIELDS)
        writer.writeheader()
        writer.writerows(records)


def habit_time_suggestion(habit_name, activity_records):
    """Suggest the most common logged completion hour, never invent a time."""
    matching = [
        row for row in activity_records
        if row["habit_name"].strip().casefold() == habit_name.strip().casefold()
        and row.get("habit_time")
    ]
    if len(matching) < 2:
        return None
    hours = defaultdict(int)
    for row in matching:
        hours[int(row["habit_time"].split(":")[0])] += 1
    most_common_hour = min(
        hours,
        key=lambda hour: (-hours[hour], hour),
    )
    return {
        "time": f"{most_common_hour:02d}:00",
        "samples": len(matching),
        "basis": "most common logged completion hour",
    }
