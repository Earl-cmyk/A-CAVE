"""Browse recent observed daily CSVs and chart Linear Regression estimates."""

import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

from data_wrangler import DAILY_EXPORT_DIR, DAILY_FIELDS
from models import predict_usage


class UsageExplorer(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=10)
        self.service = None
        self._preview_tabs = {}
        self._build_layout()

    def _build_layout(self):
        panes = ttk.Panedwindow(self, orient="horizontal")
        panes.pack(fill="both", expand=True)

        files_panel = ttk.Frame(panes, padding=(0, 0, 10, 0))
        panes.add(files_panel, weight=1)
        ttk.Label(
            files_panel, text="Observed daily CSVs", font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", pady=(0, 6))
        self.folder_label = ttk.Label(
            files_panel, text=str(DAILY_EXPORT_DIR), wraplength=220,
        )
        self.folder_label.pack(anchor="w", pady=(0, 8))
        self.files = ttk.Treeview(
            files_panel, columns=("day", "records"), show="headings", height=14,
        )
        self.files.heading("day", text="Date")
        self.files.heading("records", text="Rows")
        self.files.column("day", width=110, stretch=True)
        self.files.column("records", width=48, stretch=False, anchor="center")
        self.files.pack(fill="both", expand=True)
        self.files.bind("<Double-1>", self._open_selected)
        self.status_label = ttk.Label(
            files_panel, text="", wraplength=220, justify="left",
        )
        self.status_label.pack(anchor="w", pady=(6, 0))

        file_controls = ttk.Frame(files_panel)
        file_controls.pack(fill="x", pady=(8, 0))
        ttk.Button(
            file_controls, text="Open CSV", command=self._open_selected,
        ).pack(fill="x", pady=2)
        ttk.Button(
            file_controls, text="Refresh list", command=self.refresh,
        ).pack(fill="x", pady=2)

        view_panel = ttk.Frame(panes)
        panes.add(view_panel, weight=4)
        controls = ttk.Frame(view_panel)
        controls.pack(fill="x", pady=(0, 6))
        self.close_csv_button = ttk.Button(
            controls, text="Close selected CSV", command=self.close_selected,
        )
        self.close_csv_button.pack(side="right", padx=(5, 0))
        ttk.Button(
            controls, text="Close all CSVs", command=self.close_all,
        ).pack(side="right")

        self.views = ttk.Notebook(view_panel)
        self.views.pack(fill="both", expand=True)
        self.graph = PredictionGraph(self.views)
        self.views.add(self.graph, text="Prediction graph")

    def refresh(self, service=None):
        if service is not None:
            self.service = service
        selected = self.files.selection()
        selected_name = selected[0] if selected else None
        for item in self.files.get_children():
            self.files.delete(item)
        try:
            files = sorted(
                DAILY_EXPORT_DIR.glob("screen_time_*.csv"), reverse=True,
            )
        except OSError as error:
            messagebox.showerror("Could not read exports", str(error), parent=self)
            files = []
        current_date = date.today()
        first_date = current_date - timedelta(days=13)
        visible_files = 0
        for path in files:
            try:
                day = datetime.strptime(path.stem.removeprefix("screen_time_"), "%Y-%m-%d").date()
            except ValueError:
                continue
            if not first_date <= day <= current_date:
                continue
            try:
                with path.open("r", newline="", encoding="utf-8-sig") as file:
                    row_count = sum(1 for _ in csv.DictReader(file))
            except (OSError, UnicodeError, csv.Error) as error:
                row_count = f"! {error}"
            self.files.insert("", "end", iid=path.name, values=(day.isoformat(), row_count))
            visible_files += 1
        self.status_label.configure(
            text=(
                f"{visible_files} observed-day CSV(s). Unobserved days are not filled in."
                if visible_files else
                "No real usage CSVs yet. A-CAVE cannot backfill days before it starts tracking."
            )
        )
        if selected_name and self.files.exists(selected_name):
            self.files.selection_set(selected_name)
        if self.service is not None:
            self.graph.set_data(
                self.service.daily_records,
                self.service.regression_model,
                self.service.regression_metrics,
            )

    def _open_selected(self, _event=None):
        selection = self.files.selection()
        if not selection:
            return
        filename = selection[0]
        existing = self._preview_tabs.get(filename)
        if existing and existing.winfo_exists():
            self.views.select(existing)
            return
        path = DAILY_EXPORT_DIR / filename
        try:
            with path.open("r", newline="", encoding="utf-8-sig") as file:
                reader = csv.DictReader(file)
                fields = reader.fieldnames or []
                rows = list(reader)
        except (OSError, UnicodeError, csv.Error) as error:
            messagebox.showerror("Could not open CSV", str(error), parent=self)
            return

        preview = ttk.Frame(self.views, padding=6)
        self._populate_preview(preview, fields, rows)
        day = filename.removeprefix("screen_time_").removesuffix(".csv")
        self.views.add(preview, text=day)
        self._preview_tabs[filename] = preview
        self.views.select(preview)

    @staticmethod
    def _populate_preview(parent, fields, rows):
        if not fields:
            ttk.Label(parent, text="This CSV has no column headers.").pack(anchor="w")
            return
        table_frame = ttk.Frame(parent)
        table_frame.pack(fill="both", expand=True)
        table = ttk.Treeview(
            table_frame, columns=fields, show="headings", height=16,
        )
        vertical = ttk.Scrollbar(table_frame, orient="vertical", command=table.yview)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        for field in fields:
            table.heading(field, text=field.replace("_", " ").title())
            table.column(field, width=125, minwidth=85, stretch=False)
        for row in rows:
            table.insert("", "end", values=tuple(row.get(field, "") for field in fields))

    def close_selected(self):
        selected = self.views.select()
        if not selected or selected == str(self.graph):
            return
        widget = self.nametowidget(selected)
        for filename, preview in tuple(self._preview_tabs.items()):
            if preview == widget:
                del self._preview_tabs[filename]
                break
        self.views.forget(widget)
        widget.destroy()
        if not self._preview_tabs:
            self.views.select(self.graph)

    def close_all(self):
        for preview in tuple(self._preview_tabs.values()):
            self.views.forget(preview)
            preview.destroy()
        self._preview_tabs.clear()
        self.views.select(self.graph)


class PredictionGraph(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=8)
        self.summary = ttk.Label(self, text="", wraplength=650)
        self.summary.pack(anchor="w", pady=(0, 8))
        self.canvas = tk.Canvas(
            self, bg="#fffdf8", highlightthickness=1,
            highlightbackground="#d9e3dc",
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        self.points = []

    def set_data(self, daily_records, model, metrics):
        current = date.today()
        dates = [
            (current - timedelta(days=offset)).isoformat()
            for offset in range(13, -1, -1)
        ]
        actual_by_date = defaultdict(float)
        names = set()
        for row in daily_records:
            names.add(row["application_name"])
            if row["date"] in dates:
                actual_by_date[row["date"]] += float(row["usage_duration"])

        predictions = {}
        if model is not None:
            for day in dates:
                total = 0.0
                predicted_apps = 0
                for name in names:
                    if not any(
                        row["date"] < day and row["application_name"].casefold() == name.casefold()
                        for row in daily_records
                    ):
                        continue
                    total += predict_usage(model, daily_records, day, name)
                    predicted_apps += 1
                if predicted_apps:
                    predictions[day] = total

        self.points = [
            (day, actual_by_date.get(day), predictions.get(day))
            for day in dates
        ]
        observed_days = sum(value is not None for _, value, _ in self.points)
        if model is None:
            reason = metrics.get("reason", "The model is not trained yet.")
            model_text = f"Prediction line unavailable: {reason}"
        else:
            model_text = (
                f"Linear Regression trained on {metrics.get('samples', 0)} "
                "observed app-days from the latest 14-day window."
            )
        self.summary.configure(
            text=f"{observed_days} observed day(s) in the last 14 days. "
                 "Actual usage is solid green; model estimates are purple. "
                 f"{model_text}"
        )
        self.draw()

    def draw(self):
        canvas = self.canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 420)
        height = max(canvas.winfo_height(), 300)
        left, right, top, bottom = 58, width - 18, 30, height - 48
        chart_width = max(1, right - left)
        chart_height = max(1, bottom - top)
        values = [
            value for _, actual, predicted in self.points
            for value in (actual, predicted) if value is not None
        ]
        if not values:
            canvas.create_text(
                width / 2, height / 2,
                text="No real screen-time records in this 14-day window yet.",
                fill="#52665b", font=("Segoe UI", 11),
            )
            return
        maximum = max(values) or 1
        scale_max = max(10, maximum * 1.12)
        for index in range(5):
            value = scale_max * index / 4
            y = bottom - chart_height * index / 4
            canvas.create_line(left, y, right, y, fill="#e6ece8")
            canvas.create_text(
                left - 8, y, text=f"{value:.0f}",
                anchor="e", fill="#62746a", font=("Segoe UI", 8),
            )
        canvas.create_line(left, top, left, bottom, fill="#809187")
        canvas.create_line(left, bottom, right, bottom, fill="#809187")
        canvas.create_text(
            15, top + chart_height / 2, text="minutes",
            angle=90, fill="#62746a", font=("Segoe UI", 9),
        )

        count = len(self.points)
        x_positions = [
            left + chart_width * index / max(1, count - 1)
            for index in range(count)
        ]
        for index, (day, _, _) in enumerate(self.points):
            if index % 2 == 0 or index == count - 1:
                canvas.create_text(
                    x_positions[index], bottom + 20,
                    text=day[5:], fill="#62746a", font=("Segoe UI", 8),
                )
        actual_values = [actual for _, actual, _ in self.points]
        predicted_values = [predicted for _, _, predicted in self.points]
        self._draw_series(actual_values, x_positions, scale_max, top, chart_height, "#4a8f69")
        self._draw_series(predicted_values, x_positions, scale_max, top, chart_height, "#8970b0")
        canvas.create_line(left + 8, 12, left + 27, 12, fill="#4a8f69", width=3)
        canvas.create_text(left + 32, 12, text="Actual", anchor="w", fill="#34483f")
        canvas.create_line(left + 100, 12, left + 119, 12, fill="#8970b0", width=3)
        canvas.create_text(left + 124, 12, text="Regression prediction", anchor="w", fill="#34483f")

    def _draw_series(self, values, x_positions, scale_max, top, chart_height, color):
        previous = None
        for index, value in enumerate(values):
            if value is None:
                previous = None
                continue
            point = (
                x_positions[index],
                top + chart_height * (1 - min(value, scale_max) / scale_max),
            )
            if previous is not None:
                self.canvas.create_line(
                    previous[0], previous[1], point[0], point[1],
                    fill=color, width=2,
                )
            self.canvas.create_oval(
                point[0] - 3, point[1] - 3, point[0] + 3, point[1] + 3,
                fill=color, outline=color,
            )
            previous = point
