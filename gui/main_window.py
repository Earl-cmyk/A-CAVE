"""Primary compact Tkinter desktop companion."""

import csv
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from gui import dialogs
from gui.dashboard import Dashboard
from gui.robot_companion import RobotCompanion
from gui.robot_popup import RobotPopup
from gui.usage_explorer import UsageExplorer
from models import predict_usage
from runtime_paths import ICON_FILE
from recommendation_engine import (
    app_analysis, nighttime_usage_records, quadrant_from_ratings, robot_messages,
    scheduled_reminders,
)


class DesktopAssistant(tk.Tk):
    def __init__(self, service):
        super().__init__()
        self.service = service
        self._seen_reminders = set()
        self._reminder_queue = []
        self._active_popup = None
        self.title("A-CAVE • your screen-time buddy")
        if ICON_FILE.is_file():
            self.iconbitmap(str(ICON_FILE))
        self.geometry("850x650")
        self.minsize(740, 560)
        self.configure(bg="#f5f2eb")
        self._configure_style()
        self._build_header()
        self.service.start_live_tracking()
        self._build_tabs()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.refresh()
        self.after(60000, self._periodic_checkin)
        self.after(1000, self._check_reminders)

    def _configure_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#f5f2eb")
        style.configure("TLabel", background="#f5f2eb", foreground="#34483f", font=("Segoe UI", 10))
        style.configure("TButton", background="#d9ede3", foreground="#34483f", padding=(10, 6))
        style.map("TButton", background=[("active", "#c5e1d3")])
        style.configure("TNotebook", background="#f5f2eb", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(14, 8), background="#e9ddf1")
        style.configure("Treeview", rowheight=27, background="#fffdf8", fieldbackground="#fffdf8")
        style.configure("Treeview.Heading", background="#d9ede3", font=("Segoe UI", 9, "bold"))

    def _build_header(self):
        header = ttk.Frame(self, padding=(16, 10))
        header.pack(fill="x")
        ttk.Label(header, text="A-CAVE", font=("Segoe UI", 18, "bold")).pack(side="left")
        ttk.Label(header, text="a little buddy for your digital habits").pack(side="left", padx=12)
        self.tracking_status_label = ttk.Label(header, text="")
        self.tracking_status_label.pack(side="right", padx=(8, 0))
        self.tracking_button = ttk.Button(header, text="", command=self.toggle_tracking)
        self.tracking_button.pack(side="right", padx=4)
        ttk.Button(header, text="Import usage CSV", command=self.import_csv).pack(side="right", padx=4)
        ttk.Button(header, text="Add observation", command=self.add_observation).pack(side="right", padx=4)

    def _build_tabs(self):
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self.dashboard = Dashboard(self.tabs, self.service)
        self.tabs.add(self.dashboard, text="Dashboard")

        self.usage_explorer = UsageExplorer(self.tabs)
        self.tabs.add(self.usage_explorer, text="Data & predictions")

        apps_tab = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(apps_tab, text="Applications")
        ttk.Label(
            apps_tab,
            text=(
                "App ratings and daily limits are your input. Categories are predicted by the trained "
                "Decision Tree. Limit pop-ups are scheduled at the usual first-use hour after 2+ "
                "recorded days when the usage forecast exceeds your saved limit."
            ),
            wraplength=760,
        ).pack(anchor="w", pady=(0, 10))
        columns = ("app", "date", "minutes", "launches", "classification", "action", "prediction")
        self.app_table = ttk.Treeview(apps_tab, columns=columns, show="headings", height=13)
        titles = ("Application", "Date", "Minutes", "Launches", "Eisenhower", "Recommendation", "Prediction")
        widths = (145, 95, 70, 70, 185, 180, 90)
        for column, title, width in zip(columns, titles, widths):
            self.app_table.heading(column, text=title)
            self.app_table.column(column, width=width, stretch=column in ("app", "action"))
        self.app_table.pack(fill="both", expand=True)
        row = ttk.Frame(apps_tab)
        row.pack(fill="x", pady=(10, 0))
        ttk.Button(row, text="Rate selected application", command=self.rate_selected).pack(side="left")
        self.tree_status = ttk.Label(row, text="")
        self.tree_status.pack(side="left", padx=12)

        habits_tab = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(habits_tab, text="Habits & sleep")
        ttk.Label(
            habits_tab,
            text="Habit reminders: Q1 now, Q2 at the planned time, Q3 one hour later, Q4 no automatic popup.",
            wraplength=760,
        ).pack(anchor="w", pady=(0, 10))
        self.habit_table = ttk.Treeview(
            habits_tab, columns=("name", "target", "actual", "status", "matrix", "reminder"),
            show="headings", height=8,
        )
        for column, title, width in (
            ("name", "Habit", 180), ("target", "Target", 100), ("actual", "Recorded today", 130),
            ("status", "Status", 120), ("matrix", "Eisenhower", 90),
            ("reminder", "Reminder", 200),
        ):
            self.habit_table.heading(column, text=title)
            self.habit_table.column(column, width=width)
        self.habit_table.pack(fill="x", pady=(0, 10))
        controls = ttk.Frame(habits_tab)
        controls.pack(anchor="w", pady=(0, 16))
        ttk.Button(controls, text="Add / edit habit", command=self.edit_habit).pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Log habit activity", command=self.log_habit_activity).pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Set sleep schedule", command=self.edit_sleep).pack(side="left")
        self.sleep_label = ttk.Label(habits_tab, text="", wraplength=750)
        self.sleep_label.pack(anchor="w", pady=6)
        self.night_label = ttk.Label(habits_tab, text="", wraplength=750)
        self.night_label.pack(anchor="w", pady=6)

        robot_tab = ttk.Frame(self.tabs, padding=18)
        self.tabs.add(robot_tab, text="Robot buddy")
        ttk.Label(robot_tab, text="A data-based check-in", font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 12))
        self.robot = RobotCompanion(robot_tab)
        self.robot.pack(fill="x")
        robot_controls = ttk.Frame(robot_tab)
        robot_controls.pack(anchor="e", pady=14)
        ttk.Button(robot_controls, text="Check in with me", command=self.refresh).pack(side="left", padx=4)
        ttk.Button(robot_controls, text="Test pop-up", command=self.test_popup).pack(side="left", padx=4)
        self.source_note = ttk.Label(robot_tab, text="", wraplength=760)
        self.source_note.pack(anchor="w", pady=(8, 0))

    def refresh(self):
        self.service.refresh()
        self.dashboard.refresh()
        self.usage_explorer.refresh(self.service)
        self._refresh_apps()
        self._refresh_habits_and_sleep()
        messages = robot_messages(
            self.service.daily_records,
            self.service.regression_model,
            self.service.regression_metrics,
            self.service.tree_model,
            self.service.habits,
            self.service.sleep_schedule,
            self.service.raw_records,
            self.service.habit_activities,
        )
        self.robot.set_messages(messages)
        self.source_note.configure(text=self.service.collection_notice)
        self._refresh_tracking_controls()

    def _refresh_apps(self):
        for item in self.app_table.get_children():
            self.app_table.delete(item)
        rows = sorted(
            self.service.daily_records,
            key=lambda row: (row["date"], row["application_name"].casefold()),
            reverse=True,
        )
        for row in rows:
            analyzed = app_analysis(row, self.service.tree_model)
            prediction = "—"
            if self.service.regression_model:
                prediction = f"{predict_usage(self.service.regression_model, self.service.daily_records, row['date'], row['application_name']):.0f}m"
            self.app_table.insert("", "end", values=(
                row["application_name"], row["date"], f"{float(row['usage_duration']):.1f}",
                row.get("access_frequency") or "—", analyzed["quadrant"] or "Unrated",
                analyzed["action"], prediction,
            ))
        if self.service.tree_model:
            metrics = self.service.tree_metrics
            self.tree_status.configure(
                text=f"Tree trained • {metrics['samples']} ratings • accuracy {metrics['accuracy']:.0%}"
            )
        else:
            self.tree_status.configure(text=self.service.tree_metrics.get("reason", "Decision Tree not trained."))

    def _refresh_habits_and_sleep(self):
        for item in self.habit_table.get_children():
            self.habit_table.delete(item)
        import datetime

        today = datetime.date.today().isoformat()
        todays_rows = [row for row in self.service.daily_records if row["date"] == today]
        for habit in self.service.habits:
            actual = sum(
                float(row.get("actual_activity") or 0)
                for row in todays_rows
                if row.get("habit_name", "").strip().casefold() == habit["name"].strip().casefold()
            ) + sum(
                float(row.get("actual_activity") or 0)
                for row in self.service.habit_activities
                if row["date"] == today
                and row["habit_name"].strip().casefold() == habit["name"].strip().casefold()
            )
            target = float(habit.get("target_minutes", 0))
            status = "Complete" if target > 0 and actual >= target else "In progress"
            matrix = (
                quadrant_from_ratings(habit["importance_level"], habit["urgency_level"])
                if habit.get("importance_level") and habit.get("urgency_level")
                else "Rate habit"
            )
            self.habit_table.insert("", "end", values=(
                habit["name"], f"{target:.0f} min", f"{actual:.0f} min", status,
                matrix, habit.get("reminder", ""),
            ))
        schedule = self.service.sleep_schedule
        if schedule.get("sleep_start") and schedule.get("sleep_end"):
            self.sleep_label.configure(
                text=f"Sleep schedule: {schedule['sleep_start']} to {schedule['sleep_end']} "
                     f"(goal: {float(schedule.get('sleep_goal_hours', 8)):g} hours; "
                     "user-defined; this app does not infer sleep)."
            )
            night_rows = nighttime_usage_records(self.service.raw_records, schedule, today)
            night_total = sum(float(row["usage_duration"]) for row in night_rows)
            self.night_label.configure(
                text=f"Recorded app usage sessions starting in the latest sleep window: "
                     f"{night_total:.0f} minutes across {len(night_rows)} app record(s)."
            )
        else:
            self.sleep_label.configure(text="No sleep schedule set.")
            self.night_label.configure(text="Set a sleep schedule to review recorded nighttime app use.")

    def import_csv(self):
        path = filedialog.askopenfilename(
            title="Choose a real screen-time CSV export",
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if not path:
            return
        try:
            result = self.service.import_csv(path)
            self.refresh()
            messagebox.showinfo(
                "Usage report imported",
                f"Appended {result['records']} records ({result['recent_records']} from the last 14 days). "
                f"Skipped {result['rejected']} invalid rows.",
                parent=self,
            )
        except (OSError, UnicodeError, ValueError, csv.Error) as error:
            messagebox.showerror("Import failed", str(error), parent=self)

    def add_observation(self):
        values = dialogs.record_usage(self)
        if not values:
            return
        try:
            self.service.add_manual_observation(values)
            self.refresh()
        except (ValueError, OSError) as error:
            messagebox.showerror("Observation not saved", str(error), parent=self)

    def rate_selected(self):
        selected = self.app_table.selection()
        if not selected:
            messagebox.showinfo("Choose an application", "Select an application row first.", parent=self)
            return
        app_name = self.app_table.item(selected[0], "values")[0]
        values = dialogs.rate_application(self, app_name)
        if not values:
            return
        try:
            self.service.save_rating(app_name, values)
            self.refresh()
        except ValueError as error:
            messagebox.showerror("Rating not saved", str(error), parent=self)

    def edit_habit(self):
        selected = self.habit_table.selection()
        existing = None
        if selected:
            name = self.habit_table.item(selected[0], "values")[0]
            existing = next(
                (habit for habit in self.service.habits if habit["name"] == name),
                None,
            )
        values = dialogs.edit_habit(self, existing)
        if not values:
            return
        try:
            self.service.save_habit(values)
            self.refresh()
        except (ValueError, OSError) as error:
            messagebox.showerror("Habit not saved", str(error), parent=self)

    def log_habit_activity(self):
        names = [habit["name"] for habit in self.service.habits]
        if not names:
            messagebox.showinfo("Create a habit first", "Add a habit before logging activity.", parent=self)
            return
        values = dialogs.log_habit_activity(self, names)
        if not values:
            return
        try:
            self.service.log_habit_activity(values)
            self.refresh()
        except (ValueError, OSError, csv.Error) as error:
            messagebox.showerror("Habit activity not saved", str(error), parent=self)

    def edit_sleep(self):
        values = dialogs.edit_sleep_schedule(self, self.service.sleep_schedule)
        if not values:
            return
        try:
            self.service.save_sleep_schedule(values)
            self.refresh()
        except (ValueError, OSError) as error:
            messagebox.showerror("Schedule not saved", str(error), parent=self)

    def _periodic_checkin(self):
        self.refresh()
        self.after(60000, self._periodic_checkin)

    def test_popup(self):
        self._reminder_queue.append({
            "key": "test:popup",
            "kind": "habit",
            "message": "Pop-up test: your A-CAVE robot can slide in here with a reminder.",
        })
        self._present_next_reminder()

    def _check_reminders(self):
        if not self.winfo_exists():
            return
        import datetime

        now = datetime.datetime.now()
        today_prefix = f"{now.date().isoformat()}:"
        self._seen_reminders = {
            key for key in self._seen_reminders if key.startswith(today_prefix)
        }
        tracker = self.service.tracker
        if tracker and tracker.is_running:
            active_application, active_seconds = tracker.active_application_snapshot()
        else:
            active_application, active_seconds = None, 0.0
        due = scheduled_reminders(
            self.service.daily_records,
            self.service.regression_model,
            self.service.habits,
            self.service.sleep_schedule,
            self.service.habit_activities,
            active_application,
            active_seconds,
            now,
        )
        for reminder in due:
            if reminder["key"] not in self._seen_reminders:
                self._seen_reminders.add(reminder["key"])
                self._reminder_queue.append(reminder)
        self._present_next_reminder()
        self.after(15000, self._check_reminders)

    def _present_next_reminder(self):
        if self._active_popup is not None or not self._reminder_queue:
            return
        reminder = self._reminder_queue.pop(0)
        self._active_popup = RobotPopup(
            self,
            reminder,
            self._popup_closed,
            self._snooze_reminder,
        )

    def _popup_closed(self):
        self._active_popup = None
        self._present_next_reminder()

    def _snooze_reminder(self, reminder):
        self.after(10 * 60 * 1000, lambda: self._show_snoozed_reminder(reminder))

    def _show_snoozed_reminder(self, reminder):
        if not self.winfo_exists():
            return
        self._reminder_queue.append(reminder)
        self._present_next_reminder()

    def toggle_tracking(self):
        self.service.toggle_live_tracking()
        self.refresh()

    def _refresh_tracking_controls(self):
        status = self.service.tracking_status
        self.tracking_status_label.configure(text=status)
        self.tracking_button.configure(
            text=(
                "Resume tracking" if status == "Tracking paused"
                else "Pause tracking" if status == "Tracking live"
                else "Start tracking"
            )
        )

    def _on_close(self):
        try:
            self.service.stop_live_tracking()
        except (OSError, RuntimeError, ValueError, csv.Error) as error:
            messagebox.showerror("Tracking shutdown failed", str(error), parent=self)
        self.destroy()
