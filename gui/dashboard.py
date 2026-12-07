"""Dashboard widgets for current and recent recorded usage."""

from collections import defaultdict
from datetime import datetime
from tkinter import ttk

from models import predict_usage


class Dashboard(ttk.Frame):
    def __init__(self, parent, service):
        super().__init__(parent, padding=16)
        self.service = service
        self.summary = ttk.Label(self, text="", justify="left", font=("Segoe UI", 11))
        self.summary.pack(anchor="w", pady=(0, 12))
        self.table = ttk.Treeview(self, columns=("date", "minutes"), show="headings", height=12)
        self.table.heading("date", text="Date")
        self.table.heading("minutes", text="Recorded screen time")
        self.table.column("date", width=180)
        self.table.column("minutes", width=230, anchor="e")
        self.table.pack(fill="both", expand=True)
        self.refresh()

    def refresh(self):
        rows = self.service.daily_records
        today = datetime.now().date().isoformat()
        today_rows = [row for row in rows if row["date"] == today]
        total = sum(float(row["usage_duration"]) for row in today_rows)
        apps = defaultdict(float)
        launches = defaultdict(float)
        has_launches = False
        for row in today_rows:
            apps[row["application_name"]] += float(row["usage_duration"])
            if row.get("access_frequency"):
                launches[row["application_name"]] += float(row["access_frequency"])
                has_launches = True
        top = (
            sorted(launches.items(), key=lambda item: item[1], reverse=True)[:3]
            if has_launches else sorted(apps.items(), key=lambda item: item[1], reverse=True)[:3]
        )
        suffix = "opens" if has_launches else "minutes"
        top_text = ", ".join(f"{name} ({value:.0f} {suffix})" for name, value in top) or "No records for today"
        model = self.service.regression_model
        predictions = []
        if model:
            for name in list(dict.fromkeys(row["application_name"] for row in rows))[:3]:
                value = predict_usage(model, rows, today, name)
                predictions.append(f"{name}: {value:.0f}m")
        prediction_text = ", ".join(predictions) if predictions else self.service.regression_metrics.get(
            "reason", "Not enough data to train"
        )
        self.summary.configure(
            text=f"Today's recorded total: {total:.0f} minutes\n"
                 f"Most used today: {top_text}\n"
                 f"Predicted usage by app: {prediction_text}\n"
                 f"Actual daily records: {len(rows)}  |  Data window: 14 days preferred",
        )
        for item in self.table.get_children():
            self.table.delete(item)
        daily = defaultdict(float)
        for row in rows:
            daily[row["date"]] += float(row["usage_duration"])
        for day in sorted(daily, reverse=True)[:14]:
            self.table.insert("", "end", values=(day, f"{daily[day]:.1f} minutes"))
