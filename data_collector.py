"""Import real application-usage exports into A-CAVE's raw local dataset."""

import csv
import logging
import math
import re
import threading
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
RAW_FILE = RAW_DIR / "screen_time_data.csv"
LOG_DIR = ROOT / "data" / "logs"
LOG_FILE = LOG_DIR / "collection.log"
HABIT_ACTIVITY_FILE = RAW_DIR / "habit_activities.csv"
HABIT_ACTIVITY_FIELDS = ["date", "habit_name", "actual_activity", "habit_time", "source"]
RAW_DATA_LOCK = threading.RLock()
RAW_FIELDS = [
    "date", "application_name", "usage_duration", "access_frequency",
    "time_of_access", "source_timestamp", "importance_level",
    "urgency_level", "habit_name", "habit_target", "actual_activity",
    "sleep_start", "sleep_end", "source",
]

_ALIASES = {
    "application_name": ("application_name", "app_name", "application", "app", "process_name"),
    "usage_duration": ("usage_duration", "duration_minutes", "minutes_used", "duration", "total_time"),
    "duration_seconds": ("duration_seconds", "usage_seconds", "seconds_used"),
    "access_frequency": ("access_frequency", "launches", "number_of_launches", "opens", "launch_count"),
    "date": ("date", "usage_date", "day", "lv_date"),
    "time_of_access": ("time_of_access", "access_time", "start_time", "session_start"),
    "source_timestamp": ("source_timestamp", "timestamp", "datetime", "date_time", "session_timestamp"),
    "importance_level": ("importance_level", "importance"),
    "urgency_level": ("urgency_level", "urgency"),
    "habit_name": ("habit_name", "habit", "activity_name"),
    "habit_target": ("habit_target", "habit_target_minutes", "target_minutes"),
    "actual_activity": ("actual_activity", "actual_activity_minutes", "activity_minutes"),
    "sleep_start": ("sleep_start",),
    "sleep_end": ("sleep_end",),
}


def _logger():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("acave.collector")
    if not logger.handlers:
        handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


def native_collection_status():
    """Return the truthful availability of supported native usage history."""
    if __import__("sys").platform == "win32":
        return (
            False,
            "Windows does not provide a supported consumer API for historical "
            "per-application foreground screen time. Windows Activity History "
            "is not a per-app duration report. A-CAVE can record foreground use "
            "from startup or import an exported CSV; it cannot backfill yesterday.",
        )
    return (
        False,
        "No supported native per-application screen-time history adapter is "
        "configured for this operating system. Import an exported CSV instead.",
    )


def _header_key(value):
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


def _parse_timestamp(value):
    text = (value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M"):
            try:
                return datetime.strptime(text, pattern)
            except ValueError:
                continue
    return None


def _validate_append_target(target, expected_fields=RAW_FIELDS):
    if not target.exists() or target.stat().st_size == 0:
        return
    with target.open("r", newline="", encoding="utf-8-sig") as file:
        headers = next(csv.reader(file), [])
    if headers != expected_fields:
        raise ValueError(
            f"Refusing to append to {target}: its columns do not match A-CAVE's raw dataset schema."
        )


def import_usage_csv(source_path, destination=RAW_FILE):
    """Append supported CSV usage records, keeping their names and timestamps."""
    logger = _logger()
    source = Path(source_path)
    target = Path(destination)
    logger.info("Collection started from CSV export: %s", source)
    if not source.is_file():
        logger.error("Collection failed: source file does not exist: %s", source)
        raise FileNotFoundError(source)
    try:
        if source.resolve() == target.resolve():
            raise ValueError("Choose an exported report, not A-CAVE's raw dataset.")
        with source.open("r", newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            if not reader.fieldnames:
                raise ValueError("The selected CSV has no header row.")
            keys = {_header_key(name): name for name in reader.fieldnames}
            mapped = {}
            for field_name, aliases in _ALIASES.items():
                mapped[field_name] = next(
                    (keys[_header_key(alias)] for alias in aliases if _header_key(alias) in keys),
                    None,
                )
            if mapped["application_name"] is None or (
                mapped["usage_duration"] is None and mapped["duration_seconds"] is None
            ):
                raise ValueError(
                    "CSV must include an application name and usage duration "
                    "(minutes, or an explicitly named seconds column)."
                )

            missing = []
            if mapped["date"] is None and mapped["source_timestamp"] is None:
                missing.append("date")
            if mapped["time_of_access"] is None and mapped["source_timestamp"] is None:
                missing.append("time_of_access")
            missing.extend(
                field for field in (
                    "access_frequency", "importance_level", "urgency_level",
                    "habit_name", "habit_target", "actual_activity",
                    "sleep_start", "sleep_end",
                )
                if mapped[field] is None
            )
            logger.info("Unavailable source fields: %s", ", ".join(missing) or "none")
            rows = []
            rejected = 0
            for source_row in reader:
                app = source_row.get(mapped["application_name"]) or ""
                duration_value = source_row.get(mapped["usage_duration"] or mapped["duration_seconds"])
                try:
                    duration = float(duration_value)
                    if not math.isfinite(duration) or duration < 0:
                        raise ValueError
                    if mapped["duration_seconds"] is not None and mapped["usage_duration"] is None:
                        duration /= 60.0
                except (TypeError, ValueError):
                    rejected += 1
                    continue
                raw_timestamp = (
                    source_row.get(mapped["source_timestamp"]) or ""
                    if mapped["source_timestamp"] else ""
                ).strip()
                raw_date = (source_row.get(mapped["date"]) or "").strip() if mapped["date"] else ""
                raw_time = (
                    (source_row.get(mapped["time_of_access"]) or "").strip()
                    if mapped["time_of_access"] else ""
                )
                timestamp = _parse_timestamp(raw_timestamp) or _parse_timestamp(raw_time)
                if not raw_timestamp and timestamp and _parse_timestamp(raw_time):
                    raw_timestamp = raw_time
                if not raw_date and timestamp:
                    raw_date = timestamp.date().isoformat()
                if timestamp and (not raw_time or _parse_timestamp(raw_time)):
                    raw_time = timestamp.strftime("%H:%M:%S")
                if not raw_timestamp:
                    raw_timestamp = " ".join(part for part in (raw_date, raw_time) if part)

                row = {field: "" for field in RAW_FIELDS}
                row.update({
                    "date": raw_date,
                    "application_name": app,
                    "usage_duration": f"{duration:.6f}".rstrip("0").rstrip("."),
                    "access_frequency": (
                        (source_row.get(mapped["access_frequency"]) or "").strip()
                        if mapped["access_frequency"] else ""
                    ),
                    "time_of_access": raw_time,
                    "source_timestamp": raw_timestamp,
                    "source": str(source.resolve()),
                })
                for field in (
                    "importance_level", "urgency_level", "habit_name",
                    "habit_target", "actual_activity", "sleep_start", "sleep_end",
                ):
                    if mapped[field]:
                        row[field] = (source_row.get(mapped[field]) or "").strip()
                if app.strip():
                    rows.append(row)
                else:
                    rejected += 1

        if not rows:
            raise ValueError("No valid application usage records were found in the CSV.")

        with RAW_DATA_LOCK:
            target.parent.mkdir(parents=True, exist_ok=True)
            _validate_append_target(target)
            write_header = not target.exists() or target.stat().st_size == 0
            with target.open("a", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=RAW_FIELDS, extrasaction="ignore")
                if write_header:
                    writer.writeheader()
                writer.writerows(rows)

        recent_count = 0
        cutoff = datetime.now().date().toordinal() - 13
        for row in rows:
            parsed = _parse_timestamp(row["date"])
            if parsed and parsed.date().toordinal() >= cutoff:
                recent_count += 1
        logger.info(
            "Collection succeeded: %d rows appended; %d fall within the last 14 days; %d rejected.",
            len(rows), recent_count, rejected,
        )
        return {
            "records": len(rows),
            "recent_records": recent_count,
            "rejected": rejected,
            "missing_fields": missing,
            "destination": str(target),
        }
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        logger.exception("Collection failed: %s", error)
        raise


def _append_raw_record(record, source, destination):
    logger = _logger()
    target = Path(destination)
    try:
        with RAW_DATA_LOCK:
            target.parent.mkdir(parents=True, exist_ok=True)
            _validate_append_target(target)
            write_header = not target.exists() or target.stat().st_size == 0
            row = {field: str(record.get(field, "")) for field in RAW_FIELDS}
            row["source"] = source
            with target.open("a", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=RAW_FIELDS, extrasaction="ignore")
                if write_header:
                    writer.writeheader()
                writer.writerow(row)
        logger.info("Collection succeeded: 1 %s observation appended.", source)
    except (OSError, ValueError, csv.Error) as error:
        logger.exception("Collection failed while appending a %s record: %s", source, error)
        raise


def append_manual_record(record, destination=RAW_FILE):
    """Append one user-entered observation without replacing prior raw data."""
    _append_raw_record(record, "manual_user_observation", destination)


def append_live_usage_record(record, destination=RAW_FILE):
    """Append a Windows foreground-monitor usage segment."""
    _append_raw_record(record, "windows_foreground_monitor", destination)


def append_habit_activity(record, destination=HABIT_ACTIVITY_FILE):
    logger = _logger()
    target = Path(destination)
    row = {field: str(record.get(field, "")) for field in HABIT_ACTIVITY_FIELDS}
    row["source"] = "user_logged_habit"
    try:
        with RAW_DATA_LOCK:
            target.parent.mkdir(parents=True, exist_ok=True)
            _validate_append_target(target, HABIT_ACTIVITY_FIELDS)
            write_header = not target.exists() or target.stat().st_size == 0
            with target.open("a", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=HABIT_ACTIVITY_FIELDS)
                if write_header:
                    writer.writeheader()
                writer.writerow(row)
        logger.info("Collection succeeded: 1 user-logged habit activity appended.")
    except (OSError, ValueError, csv.Error) as error:
        logger.exception("Could not save habit activity: %s", error)
        raise


def collect_recent_usage():
    """Report that native collection is unavailable and direct callers to import."""
    available, message = native_collection_status()
    logger = _logger()
    logger.info("Collection check at %s", datetime.now().isoformat(timespec="seconds"))
    if not available:
        logger.warning("Native collection unavailable: %s", message)
    return {"available": available, "message": message}
