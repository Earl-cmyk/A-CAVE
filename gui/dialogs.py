"""Small Tkinter dialogs for recording and configuring user data."""

import tkinter as tk
from tkinter import messagebox, ttk


def _form(parent, title, fields, initial=None):
    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.configure(bg="#f5f2eb")
    dialog.resizable(False, False)
    values = {}
    for index, (key, label, default) in enumerate(fields):
        ttk.Label(dialog, text=label).grid(row=index, column=0, padx=14, pady=7, sticky="w")
        entry = ttk.Entry(dialog, width=30)
        entry.insert(0, (initial or {}).get(key, default))
        entry.grid(row=index, column=1, padx=14, pady=7)
        values[key] = entry

    result = {}

    def save():
        result.update({key: entry.get().strip() for key, entry in values.items()})
        dialog.destroy()

    buttons = ttk.Frame(dialog)
    buttons.grid(row=len(fields), column=0, columnspan=2, pady=12)
    ttk.Button(buttons, text="Save", command=save).pack(side="left", padx=5)
    ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="left", padx=5)
    dialog.transient(parent)
    dialog.grab_set()
    parent.wait_window(dialog)
    return result or None


def record_usage(parent):
    import datetime

    return _form(parent, "Add a manual usage observation", [
        ("date", "Date (YYYY-MM-DD)", datetime.date.today().isoformat()),
        ("application_name", "Application", ""),
        ("usage_duration", "Usage duration (minutes)", ""),
        ("access_frequency", "Launches (optional)", ""),
        ("time_of_access", "Access time (HH:MM, optional)", ""),
        ("habit_name", "Habit/activity name (optional)", ""),
        ("habit_target", "Habit target (minutes, optional)", ""),
        ("actual_activity", "Activity actually done (minutes)", "0"),
    ])


def rate_application(parent, app_name):
    return _form(parent, f"Rate {app_name}", [
        ("importance_level", "Importance (1-5)", "3"),
        ("urgency_level", "Urgency (1-5)", "3"),
        ("usage_limit_minutes", "Daily usage limit (minutes, optional)", ""),
    ])


def edit_habit(parent, existing=None):
    return _form(parent, "Set a habit", [
        ("name", "Habit name", ""),
        ("target_minutes", "Daily target (minutes)", ""),
        ("importance_level", "Importance (1-5)", ""),
        ("urgency_level", "Urgency (1-5)", ""),
        ("reminder", "Reminder note", ""),
        ("reminder_time", "Reminder time (HH:MM, optional)", ""),
    ], existing)


def log_habit_activity(parent, habit_names):
    import datetime

    dialog = tk.Toplevel(parent)
    dialog.title("Log a completed habit")
    dialog.configure(bg="#f5f2eb")
    dialog.resizable(False, False)
    fields = {}
    date_value = datetime.date.today().isoformat()
    time_value = datetime.datetime.now().strftime("%H:%M")
    options = [
        ("date", "Date (YYYY-MM-DD)", date_value),
        ("habit_name", "Habit", habit_names[0] if habit_names else ""),
        ("habit_time", "Completion time (HH:MM)", time_value),
        ("actual_activity", "Completed duration (minutes)", ""),
    ]
    for index, (key, label, default) in enumerate(options):
        ttk.Label(dialog, text=label).grid(row=index, column=0, padx=14, pady=7, sticky="w")
        if key == "habit_name":
            widget = ttk.Combobox(dialog, width=28, values=habit_names, state="readonly")
            if habit_names:
                widget.current(0)
        else:
            widget = ttk.Entry(dialog, width=30)
            widget.insert(0, default)
        widget.grid(row=index, column=1, padx=14, pady=7)
        fields[key] = widget

    result = {}

    def save():
        result.update({key: widget.get().strip() for key, widget in fields.items()})
        dialog.destroy()

    buttons = ttk.Frame(dialog)
    buttons.grid(row=len(options), column=0, columnspan=2, pady=12)
    ttk.Button(buttons, text="Save", command=save).pack(side="left", padx=5)
    ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="left", padx=5)
    dialog.transient(parent)
    dialog.grab_set()
    parent.wait_window(dialog)
    return result or None


def edit_sleep_schedule(parent, existing):
    values = _form(parent, "Sleep schedule", [
        ("sleep_start", "Sleep time (HH:MM)", "23:00"),
        ("sleep_end", "Wake time (HH:MM)", "07:00"),
        ("sleep_goal_hours", "Sleep goal (hours)", "8"),
    ], existing)
    if values and any(values.values()):
        return values
    if values is not None:
        messagebox.showwarning("Schedule required", "Enter both a sleep and wake time.", parent=parent)
    return values
