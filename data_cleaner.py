"""Validation and cleanup for locally imported screen-time records."""

import csv
import math
import re
from datetime import datetime, time
from pathlib import Path

from data_collector import RAW_DATA_LOCK, RAW_FILE, RAW_FIELDS, ROOT


CLEAN_FILE = ROOT / "data" / "processed" / "cleaned_screen_time.csv"
DEMO_DATA_FILE = ROOT / "sample_data.csv"


def normalize_application_name(value):
    return re.sub(r"\s+", " ", (value or "").strip()).casefold()


def _parse_date(value):
    text = (value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        for pattern in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(text, pattern).date().isoformat()
            except ValueError:
                continue
    return None


def _number(value, integer=False):
    text = (value or "").strip()
    if not text:
        return ""
    try:
        number = float(text)
        if not math.isfinite(number) or number < 0:
            return ""
        if integer:
            if not number.is_integer():
                return ""
            return str(int(number))
        return f"{number:.6f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


def _valid_time(value):
    text = (value or "").strip()
    if not text:
        return ""
    try:
        time.fromisoformat(text.replace("Z", "+00:00"))
        return text
    except ValueError:
        if "T" in text or (" " in text and ":" in text):
            try:
                datetime.fromisoformat(text.replace("Z", "+00:00"))
                return text
            except ValueError:
                pass
        for pattern in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M:%S %p"):
            try:
                datetime.strptime(text, pattern)
                return text
            except ValueError:
                continue
    return ""


def clean_records(records):
    cleaned = []
    seen = set()
    skipped = 0
    demo_excluded = 0
    missing = {field: 0 for field in ("access_frequency", "time_of_access", "importance_level", "urgency_level")}

    for source in records:
        source_path = (source.get("source") or "").strip()
        if source_path and Path(source_path).resolve() == DEMO_DATA_FILE.resolve():
            demo_excluded += 1
            continue
        app = source.get("application_name") or ""
        day = _parse_date(source.get("date"))
        duration = _number(source.get("usage_duration"))
        if not app.strip() or not day or duration == "":
            skipped += 1
            continue

        row = {field: (source.get(field) or "").strip() for field in RAW_FIELDS}
        row.update({
            "date": day,
            "application_name": app,
            "usage_duration": duration,
            "access_frequency": _number(source.get("access_frequency"), integer=True),
            "time_of_access": _valid_time(source.get("time_of_access")),
            "source_timestamp": (source.get("source_timestamp") or "").strip(),
            "source": (source.get("source") or "").strip(),
        })
        for field in ("importance_level", "urgency_level"):
            value = _number(source.get(field), integer=True)
            row[field] = value if value in ("1", "2", "3", "4", "5") else ""
        for field in ("habit_target", "actual_activity"):
            row[field] = _number(source.get(field))
        for field in missing:
            if not row[field]:
                missing[field] += 1

        identity = (
            day, normalize_application_name(app), row["time_of_access"],
            row["source_timestamp"], duration,
        )
        if identity in seen:
            continue
        seen.add(identity)
        cleaned.append(row)

    cleaned.sort(key=lambda row: (row["date"], row["application_name"].casefold()))
    return cleaned, {
        "kept": len(cleaned),
        "skipped": skipped,
        "demo_excluded": demo_excluded,
        "missing_fields": missing,
    }


def clean_file(source_path=RAW_FILE, destination=CLEAN_FILE):
    source = Path(source_path)
    if not source.exists():
        records = []
    else:
        with RAW_DATA_LOCK:
            with source.open("r", newline="", encoding="utf-8-sig") as file:
                records = list(csv.DictReader(file))
    cleaned, report = clean_records(records)
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=RAW_FIELDS)
        writer.writeheader()
        writer.writerows(cleaned)
    return cleaned, report
