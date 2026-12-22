"""A-CAVE desktop entry point and application-level orchestration."""

import argparse
import csv
import json
import logging
import math
from datetime import datetime

from data_cleaner import CLEAN_FILE, clean_file, normalize_application_name
from data_collector import (
    LOG_DIR, RAW_DIR, RAW_FILE, append_habit_activity, append_manual_record,
    collect_recent_usage, import_usage_csv,
)
from data_wrangler import (
    DAILY_EXPORT_DIR, DAILY_FILE, DAILY_FIELDS, habit_time_suggestion,
    load_habit_activities, recent_daily_usage, write_daily_usage,
    write_habit_activities, write_recent_daily_exports,
)
from gui.main_window import DesktopAssistant
from models import train_decision_tree, train_linear_regression
from runtime_paths import ROOT, initialize_user_data
from windows_tracker import WindowsForegroundTracker


RATINGS_FILE = RAW_DIR / "application_ratings.csv"
HABITS_FILE = RAW_DIR / "habits.json"
SLEEP_FILE = RAW_DIR / "sleep_schedule.json"


class ACaveService:
    """Coordinates local persistence, processing, models, and recommendations."""

    def __init__(self):
        initialize_user_data()
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        CLEAN_FILE.parent.mkdir(parents=True, exist_ok=True)
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=LOG_DIR / "acave.log",
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(message)s",
            encoding="utf-8",
        )
        self.daily_records = []
        self.model_training_records = []
        self.daily_export_files = []
        self.raw_records = []
        self.ratings = {}
        self.habits = []
        self.habit_activities = []
        self.sleep_schedule = {}
        self.tracker = None
        self.tracking_error = ""
        self.regression_model = None
        self.tree_model = None
        self.regression_metrics = {"reason": "Not trained"}
        self.tree_metrics = {"reason": "Not trained"}
        self.data_warnings = []
        self.native_collection_notice = collect_recent_usage()["message"]
        self.legacy_warning = ""
        self.collection_notice = self.native_collection_notice
        self._migrate_legacy_records()
        self.refresh()

    def refresh(self):
        cleaned, report = clean_file()
        self.raw_records = cleaned
        self.ratings = self._load_ratings()
        self.data_warnings = []
        self.habits = self._load_json(HABITS_FILE, [])
        if report["demo_excluded"]:
            self.data_warnings.append(
                f"Excluded {report['demo_excluded']} rows imported from the bundled demo "
                "file; they remain in raw storage but are not used for analysis."
            )
        self.habit_activities = load_habit_activities()
        write_habit_activities(self.habit_activities)
        self.sleep_schedule = self._load_json(SLEEP_FILE, {})
        self.daily_records = write_daily_usage(cleaned)
        for row in self.daily_records:
            profile = self.ratings.get(normalize_application_name(row["application_name"]), {})
            row["importance_level"] = row["importance_level"] or profile.get("importance_level", "")
            row["urgency_level"] = row["urgency_level"] or profile.get("urgency_level", "")
            row["usage_limit_minutes"] = profile.get("usage_limit_minutes", "")
        self._write_daily_processed()
        today = datetime.now().date()
        self.model_training_records = recent_daily_usage(self.daily_records, today=today)
        self.daily_export_files = write_recent_daily_exports(
            self.daily_records, destination=DAILY_EXPORT_DIR, today=today,
        )
        self.regression_model, self.regression_metrics = train_linear_regression(
            self.model_training_records
        )
        self.tree_model, self.tree_metrics = train_decision_tree(
            self.model_training_records
        )
        logging.info(
            "Data refreshed: %d cleaned records, %d daily app records, %d invalid skipped, "
            "%d demo rows excluded, %d observed-day CSV exports; "
            "missing fields=%s",
            report["kept"], len(self.daily_records), report["skipped"],
            report["demo_excluded"], len(self.daily_export_files), report["missing_fields"],
        )
        self._update_collection_notice()

    def import_csv(self, source_path):
        return import_usage_csv(source_path)

    def add_manual_observation(self, values):
        try:
            datetime.strptime(values.get("date", ""), "%Y-%m-%d")
        except ValueError as error:
            raise ValueError("Use a valid YYYY-MM-DD date.") from error
        app = values.get("application_name", "").strip()
        if not app:
            raise ValueError("Application name is required.")
        duration = self._nonnegative(values.get("usage_duration"), "Usage duration")
        frequency = self._optional_nonnegative_int(values.get("access_frequency"), "Launch count")
        target = self._optional_nonnegative(values.get("habit_target"), "Habit target")
        actual = self._nonnegative(values.get("actual_activity") or "0", "Actual activity")
        access_time = values.get("time_of_access", "").strip()
        if access_time:
            self._validate_time(access_time, "Access time")
        timestamp = f"{values['date']} {access_time}".strip()
        append_manual_record({
            "date": values["date"],
            "application_name": app,
            "usage_duration": duration,
            "access_frequency": frequency,
            "time_of_access": access_time,
            "source_timestamp": timestamp,
            "habit_name": values.get("habit_name", "").strip(),
            "habit_target": target,
            "actual_activity": actual,
        })

    def start_live_tracking(self):
        if self.tracker and self.tracker.is_running:
            return True
        try:
            self.tracker = WindowsForegroundTracker()
            self.tracker.start()
            self.tracking_error = ""
            self._update_collection_notice()
            return True
        except (OSError, RuntimeError, ValueError) as error:
            self.tracking_error = str(error)
            logging.exception("Automatic foreground tracking could not start.")
            self._update_collection_notice()
            return False

    def toggle_live_tracking(self):
        if self.tracker and self.tracker.is_running and not self.tracker.is_paused:
            self.tracker.pause()
        elif self.tracker and self.tracker.is_running:
            self.tracker.resume()
        else:
            self.start_live_tracking()
        self._update_collection_notice()

    def stop_live_tracking(self):
        if self.tracker and self.tracker.is_running:
            self.tracker.stop()
        self.refresh()

    @property
    def tracking_status(self):
        if self.tracking_error or (self.tracker and self.tracker.error):
            return "Tracking unavailable"
        if not self.tracker or not self.tracker.is_running:
            return "Tracking stopped"
        return "Tracking paused" if self.tracker.is_paused else "Tracking live"

    def log_habit_activity(self, values):
        date_value = values.get("date", "")
        try:
            datetime.strptime(date_value, "%Y-%m-%d")
        except ValueError as error:
            raise ValueError("Use a valid YYYY-MM-DD date.") from error
        name = values.get("habit_name", "").strip()
        habit = next(
            (item for item in self.habits if item["name"].casefold() == name.casefold()),
            None,
        )
        if not habit:
            raise ValueError("Choose a habit from your saved habit list.")
        duration = self._nonnegative(values.get("actual_activity"), "Activity duration")
        time_value = values.get("habit_time", "").strip()
        self._validate_time(time_value, "Activity time")
        append_habit_activity({
            "date": date_value,
            "habit_name": habit["name"],
            "actual_activity": duration,
            "habit_time": time_value,
        })

    def save_rating(self, app_name, values):
        importance = self._rating(values.get("importance_level"), "Importance")
        urgency = self._rating(values.get("urgency_level"), "Urgency")
        limit = self._optional_nonnegative(values.get("usage_limit_minutes"), "Daily usage limit")
        self.ratings[normalize_application_name(app_name)] = {
            "application_name": app_name,
            "importance_level": importance,
            "urgency_level": urgency,
            "usage_limit_minutes": limit,
        }
        with RATINGS_FILE.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=(
                "application_name", "importance_level", "urgency_level", "usage_limit_minutes",
            ))
            writer.writeheader()
            writer.writerows(self.ratings.values())

    def save_habit(self, values):
        name = values.get("name", "").strip()
        if not name:
            raise ValueError("Habit name is required.")
        target = self._nonnegative(values.get("target_minutes"), "Daily target")
        habits = [
            habit for habit in self.habits
            if habit["name"].casefold() != name.casefold()
        ]
        habits.append({
            "name": name,
            "target_minutes": target,
            "importance_level": self._rating(
                values.get("importance_level"), "Habit importance"
            ),
            "urgency_level": self._rating(
                values.get("urgency_level"), "Habit urgency"
            ),
            "reminder": values.get("reminder", "").strip(),
            "reminder_time": self._optional_time(values.get("reminder_time"), "Reminder time"),
        })
        habits.sort(key=lambda habit: habit["name"].casefold())
        self._save_json(HABITS_FILE, habits)

    def save_sleep_schedule(self, values):
        start = values.get("sleep_start", "").strip()
        end = values.get("sleep_end", "").strip()
        self._validate_time(start, "Sleep time")
        self._validate_time(end, "Wake time")
        if start == end:
            raise ValueError("Sleep time and wake time must be different.")
        goal = float(self._nonnegative(values.get("sleep_goal_hours") or "8", "Sleep goal"))
        if goal < 4 or goal > 12:
            raise ValueError("Sleep goal must be between 4 and 12 hours.")
        self.sleep_schedule = {
            "sleep_start": start,
            "sleep_end": end,
            "sleep_goal_hours": goal,
        }
        self._save_json(SLEEP_FILE, self.sleep_schedule)

    def suggest_habit_time(self, habit_name):
        return habit_time_suggestion(habit_name, self.habit_activities)

    def _migrate_legacy_records(self):
        legacy = ROOT / "acave_usage.csv"
        if not legacy.exists():
            return
        existing = []
        if RAW_FILE.exists():
            with RAW_FILE.open("r", newline="", encoding="utf-8-sig") as file:
                existing = list(csv.DictReader(file))
        if existing:
            return
        try:
            result = import_usage_csv(legacy)
            logging.info("Migrated %d legacy usage records from %s", result["records"], legacy)
        except (OSError, UnicodeError, ValueError, csv.Error) as error:
            self.legacy_warning = (
                f"Legacy usage file could not be imported: {error}. "
                "The original file was left unchanged."
            )
            logging.exception("Legacy data migration failed")

    def _load_ratings(self):
        if not RATINGS_FILE.exists():
            return {}
        with RATINGS_FILE.open("r", newline="", encoding="utf-8-sig") as file:
            return {
                normalize_application_name(row["application_name"]): row
                for row in csv.DictReader(file)
                if row.get("application_name")
            }

    def _load_json(self, path, fallback):
        if not path.exists():
            return fallback
        try:
            with path.open("r", encoding="utf-8") as file:
                data = json.load(file)
            return data
        except (OSError, json.JSONDecodeError) as error:
            logging.error("Could not read %s: %s", path, error)
            self.data_warnings.append(
                f"Settings warning: {path.name} could not be read ({error}); original file was left unchanged."
            )
            return fallback

    @staticmethod
    def _save_json(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(data, file, indent=2, ensure_ascii=False)
        temporary.replace(path)

    def _write_daily_processed(self):
        DAILY_FILE.parent.mkdir(parents=True, exist_ok=True)
        with DAILY_FILE.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=DAILY_FIELDS)
            writer.writeheader()
            writer.writerows(self.daily_records)

    def _update_collection_notice(self):
        self.collection_notice = self.native_collection_notice
        self.collection_notice += f"\nForeground monitor: {self.tracking_status}."
        if self.tracker and self.tracker.is_running:
            self.collection_notice += (
                " It records foreground process names while A-CAVE is open, "
                "checkpoints every minute, and pauses after 2 minutes without input."
            )
        if self.tracker and self.tracker.error:
            self.collection_notice += f" Tracking stopped after an error: {self.tracker.error}"
        elif self.tracking_error:
            self.collection_notice += f" Tracking could not start: {self.tracking_error}"
        if self.legacy_warning:
            self.collection_notice += "\n" + self.legacy_warning
        if self.data_warnings:
            self.collection_notice += "\n" + "\n".join(self.data_warnings)

    @staticmethod
    def _nonnegative(value, label):
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{label} must be a non-negative number.") from error
        if not math.isfinite(number) or number < 0:
            raise ValueError(f"{label} must be a non-negative number.")
        return f"{number:.6f}".rstrip("0").rstrip(".")

    @classmethod
    def _optional_nonnegative(cls, value, label):
        return "" if not str(value or "").strip() else cls._nonnegative(value, label)

    @classmethod
    def _optional_nonnegative_int(cls, value, label):
        if not str(value or "").strip():
            return ""
        number = cls._nonnegative(value, label)
        if float(number) != int(float(number)):
            raise ValueError(f"{label} must be a whole number.")
        return str(int(float(number)))

    @staticmethod
    def _rating(value, label):
        try:
            rating = int(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{label} must be a whole number from 1 to 5.") from error
        if rating < 1 or rating > 5:
            raise ValueError(f"{label} must be a whole number from 1 to 5.")
        return str(rating)

    @staticmethod
    def _validate_time(value, label):
        try:
            datetime.strptime(value, "%H:%M")
        except ValueError as error:
            raise ValueError(f"{label} must use 24-hour HH:MM format.") from error

    @classmethod
    def _optional_time(cls, value, label):
        text = str(value or "").strip()
        if text:
            cls._validate_time(text, label)
        return text


def main():
    parser = argparse.ArgumentParser(description="A-CAVE screen-time and habit assistant")
    parser.parse_args()
    service = ACaveService()
    app = DesktopAssistant(service)
    app.mainloop()


if __name__ == "__main__":
    main()
