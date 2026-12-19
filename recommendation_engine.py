"""Turn observed records and trained model outputs into actionable guidance."""

from collections import defaultdict
from datetime import datetime, timedelta

from data_wrangler import habit_time_suggestion
from models import quadrant_from_ratings, predict_application_class, predict_usage


def daily_totals(daily_records):
    totals = defaultdict(float)
    for row in daily_records:
        totals[row["date"]] += float(row["usage_duration"])
    return dict(totals)


def app_totals_for_date(daily_records, date_value):
    return [
        row for row in daily_records if row["date"] == date_value
    ]


def app_analysis(row, tree_model):
    result = dict(row)
    result["quadrant"] = None
    result["action"] = "Add importance and urgency ratings to train the Decision Tree."
    if tree_model is not None and row.get("importance_level") and row.get("urgency_level"):
        quadrant, label = predict_application_class(
            tree_model, row["importance_level"], row["urgency_level"],
            row["usage_duration"], row.get("access_frequency") or 0,
        )
        result["quadrant"] = quadrant
        result["action"] = f"{label}."
    return result


def predicted_app_access_time(daily_records, application_name, target_date):
    """Predict an app's usual first-use hour from at least two earlier days."""
    app_key = _app_key(application_name)
    times_by_day = defaultdict(list)
    for row in daily_records:
        if row["date"] >= target_date or _app_key(row["application_name"]) != app_key:
            continue
        access_time = _parse_time(row.get("time_of_access", ""))
        if access_time:
            times_by_day[row["date"]].append(access_time)
    if len(times_by_day) < 2:
        return None

    hours = defaultdict(int)
    for access_times in times_by_day.values():
        hours[min(access_times).hour] += 1
    predicted_hour = min(hours, key=lambda hour: (-hours[hour], hour))
    return {
        "time": f"{predicted_hour:02d}:00",
        "samples": len(times_by_day),
        "basis": "most common first-use hour",
    }


def robot_messages(
    daily_records, regression_model, regression_metrics, tree_model, habits, sleep,
    raw_records=None, habit_activities=None,
):
    messages = []
    today = datetime.now().date().isoformat()
    today_rows = app_totals_for_date(daily_records, today)
    for row in today_rows:
        limit = float(row.get("usage_limit_minutes") or 0)
        actual = float(row["usage_duration"])
        if limit > 0 and actual > limit:
            messages.append(
                f"Your recorded {row['application_name']} use is {actual:.0f} minutes, "
                f"above your {limit:.0f}-minute daily limit."
            )
    if not today_rows:
        messages.append(
            "Hi! I don't have any usage records for today yet. Import a real usage report "
            "or add a manual observation to get a check-in based on your data."
        )
    elif regression_model is None:
        messages.append(
            "I can see today's recorded app activity, but I need at least three daily records "
            "before I can train the usage predictor."
        )
    else:
        baseline_dates = sorted({row["date"] for row in daily_records if row["date"] < today})
        if baseline_dates:
            recent_dates = baseline_dates[-7:]
            baseline = sum(
                sum(float(row["usage_duration"]) for row in daily_records if row["date"] == day)
                for day in recent_dates
            ) / len(recent_dates)
            actual = sum(float(row["usage_duration"]) for row in today_rows)
            if actual > baseline * 1.15:
                messages.append(
                    f"Your recorded screen time so far today is {actual:.0f} minutes, above your recent "
                    f"daily average of {baseline:.0f} minutes."
                )
            else:
                messages.append(
                    f"Your recorded screen time so far today is {actual:.0f} minutes; your recent "
                    f"daily average is {baseline:.0f} minutes."
                )
        for row in sorted(today_rows, key=lambda item: float(item["usage_duration"]), reverse=True)[:2]:
            predicted = predict_usage(
                regression_model, daily_records, today, row["application_name"]
            )
            limit = float(row.get("usage_limit_minutes") or 0)
            actual_usage = float(row["usage_duration"])
            if limit > 0 and predicted > limit:
                messages.append(
                    f"Your {row['application_name']} prediction is {predicted:.0f} minutes, "
                    f"above your {limit:.0f}-minute daily limit. Want to take a break?"
                )
            elif limit > 0 and actual_usage <= limit:
                messages.append(
                    f"For {row['application_name']}, the prediction is {predicted:.0f} minutes "
                    f"against your {limit:.0f}-minute limit."
                )
            else:
                messages.append(
                    f"For {row['application_name']}, the Linear Regression estimate is "
                    f"{predicted:.0f} minutes for a similar day (training MAE "
                    f"{regression_metrics['mae']:.1f} min)."
                )
    if tree_model is not None:
        rated_rows = [
            row for row in today_rows
            if row.get("importance_level") and row.get("urgency_level")
        ]
        if rated_rows:
            row = max(rated_rows, key=lambda item: float(item["usage_duration"]))
            quadrant, label = predict_application_class(
                tree_model, row["importance_level"], row["urgency_level"],
                row["usage_duration"], row.get("access_frequency") or 0,
            )
            messages.append(
                f"Based on your ratings and recorded activity, the Decision Tree places "
                f"{row['application_name']} in {quadrant}: {label}."
            )
            reduction_candidates = []
            for candidate in rated_rows:
                predicted_class, class_label = predict_application_class(
                    tree_model, candidate["importance_level"], candidate["urgency_level"],
                    candidate["usage_duration"], candidate.get("access_frequency") or 0,
                )
                if predicted_class in ("Q3", "Q4"):
                    reduction_candidates.append((candidate, predicted_class, class_label))
            if reduction_candidates:
                candidate, predicted_class, class_label = max(
                    reduction_candidates,
                    key=lambda item: float(item[0]["usage_duration"]),
                )
                messages.append(
                    f"If you want to reduce app time, the Decision Tree puts "
                    f"{candidate['application_name']} in {predicted_class} "
                    f"({class_label}); its recorded use today is "
                    f"{float(candidate['usage_duration']):.0f} minutes."
                )

    for habit in habits:
        target = float(habit.get("target_minutes", 0))
        if target <= 0:
            continue
        if not habit.get("importance_level") or not habit.get("urgency_level"):
            messages.append(
                f"Set importance and urgency ratings for {habit['name']} to enable "
                "Eisenhower-based habit reminders."
            )
        activity = sum(
            float(row.get("actual_activity") or 0)
            for row in today_rows
            if row.get("habit_name", "").strip().casefold() == habit["name"].strip().casefold()
        ) + sum(
            float(row.get("actual_activity") or 0)
            for row in habit_activities or []
            if row["date"] == today
            and row["habit_name"].strip().casefold() == habit["name"].strip().casefold()
        )
        if activity < target:
            messages.append(
                f"Friendly habit reminder: {habit['name']} has {activity:.0f} of "
                f"{target:.0f} minutes recorded today."
            )
            reminder_time = _parse_time(habit.get("reminder_time", ""))
            if reminder_time and _within_next_minutes(reminder_time, 15):
                messages.append(f"It's your scheduled time for {habit['name']}.")
        else:
            messages.append(f"Nice work! {habit['name']} reached its {target:.0f}-minute goal today.")
        suggestion = habit_time_suggestion(habit["name"], habit_activities or [])
        if suggestion:
            messages.append(
                f"For {habit['name']}, your most common logged completion time is "
                f"{suggestion['time']} ({suggestion['samples']} timed logs)."
            )
        else:
            messages.append(
                f"Log {habit['name']} at least twice with a time to get a personal "
                "schedule suggestion; I won't guess an optimal time."
            )

    if sleep.get("sleep_start") and sleep.get("sleep_end"):
        usage_rows = raw_records if raw_records is not None else daily_records
        goal_hours = float(sleep.get("sleep_goal_hours", 8))
        window_minutes = _sleep_window_minutes(sleep["sleep_start"], sleep["sleep_end"])
        target_bedtime = _minutes_to_time(
            _time_to_minutes(sleep["sleep_end"]) - int(goal_hours * 60)
        )
        wind_down = _minutes_to_time(
            _time_to_minutes(target_bedtime) - 30
        )
        if window_minutes < goal_hours * 60:
            messages.append(
                f"Your configured sleep window is {window_minutes / 60:.1f} hours. "
                f"To target {goal_hours:g} hours before {sleep['sleep_end']}, aim for "
                f"lights-out by {target_bedtime} and start winding down around {wind_down}."
            )
        else:
            messages.append(
                f"Your configured window allows {window_minutes / 60:.1f} hours. "
                f"For your {goal_hours:g}-hour goal, a wind-down around {wind_down} "
                f"supports a {target_bedtime} bedtime."
            )
        current_minute = _time_to_minutes(datetime.now().strftime("%H:%M"))
        wind_down_minute = _time_to_minutes(wind_down)
        wake_minute = _time_to_minutes(sleep["sleep_end"])
        minutes_since_wind_down = (current_minute - wind_down_minute) % (24 * 60)
        wind_down_window = (wake_minute - wind_down_minute) % (24 * 60)
        if minutes_since_wind_down <= wind_down_window:
            if minutes_since_wind_down < 30:
                messages.append(
                    f"It's your wind-down time. Wrap up non-urgent tasks and aim "
                    f"for lights-out by {target_bedtime}."
                )
            else:
                messages.append(
                    f"It's past your {target_bedtime} target bedtime. If tasks remain, "
                    "consider moving non-urgent ones to tomorrow to protect your sleep goal."
                )
        night_rows = nighttime_usage_records(usage_rows, sleep, today)
        if night_rows:
            total = sum(float(row["usage_duration"]) for row in night_rows)
            messages.append(
                f"I found {total:.0f} minutes of recorded app use beginning during "
                f"your latest sleep window across {len(night_rows)} record(s). "
                "This is app activity, not measured sleep."
            )
    if not messages:
        messages.append("I'm here when you need me. Import usage records or set a habit for a data-based check-in.")
    return messages


def scheduled_reminders(
    daily_records,
    regression_model,
    habits,
    sleep,
    habit_activities,
    active_application,
    active_seconds,
    now=None,
):
    """Return time- or observation-triggered popups supported by the user's data."""
    now = now or datetime.now()
    today = now.date().isoformat()
    current_minute = now.hour * 60 + now.minute
    reminders = []

    def add(key, kind, message):
        reminders.append({
            "key": f"{today}:{key}",
            "kind": kind,
            "message": message,
        })

    today_rows = app_totals_for_date(daily_records, today)
    if regression_model is not None:
        latest_limited_rows = {}
        for row in sorted(daily_records, key=lambda item: item["date"]):
            if row["date"] >= today or float(row.get("usage_limit_minutes") or 0) <= 0:
                continue
            latest_limited_rows[_app_key(row["application_name"])] = row
        active_key = _app_key(active_application) if active_application else None
        for app_key, row in latest_limited_rows.items():
            if app_key == active_key:
                continue
            limit = float(row["usage_limit_minutes"])
            predicted = predict_usage(
                regression_model, daily_records, today, row["application_name"]
            )
            predicted_time = predicted_app_access_time(
                daily_records, row["application_name"], today
            )
            if predicted <= limit or not predicted_time:
                continue
            due_time = _parse_time(predicted_time["time"])
            if current_minute != due_time.hour * 60 + due_time.minute:
                continue
            add(
                f"prediction-time:{app_key}",
                "prediction",
                f"You usually start using {row['application_name']} around "
                f"{predicted_time['time']}. Recent records predict about "
                f"{predicted:.0f} minutes today, above your {limit:.0f}-minute "
                "limit. Consider setting a boundary before you open it.",
            )

    for habit in habits:
        name = habit["name"]
        target = float(habit.get("target_minutes", 0))
        if target <= 0:
            continue
        has_ratings = bool(habit.get("importance_level") and habit.get("urgency_level"))
        quadrant = (
            quadrant_from_ratings(habit["importance_level"], habit["urgency_level"])
            if has_ratings else None
        )
        if quadrant == "Q4":
            continue
        completed = sum(
            float(row.get("actual_activity") or 0)
            for row in today_rows
            if row.get("habit_name", "").strip().casefold() == name.strip().casefold()
        ) + sum(
            float(row.get("actual_activity") or 0)
            for row in habit_activities
            if row["date"] == today
            and row["habit_name"].strip().casefold() == name.strip().casefold()
        )
        if target > 0 and completed >= target:
            add(
                f"habit-complete:{name.casefold()}",
                "achievement",
                f"Nice work! You've reached your {target:.0f}-minute goal for "
                f"{name} today. That's {completed:.0f} minutes logged.",
            )
            continue

        reminder_time = _parse_time(habit.get("reminder_time", ""))
        suggestion = habit_time_suggestion(name, habit_activities)
        suggested_time = _parse_time(suggestion["time"]) if suggestion else None
        planned_time = reminder_time or suggested_time
        if has_ratings:
            due_time = None
            description = ""
            if quadrant == "Q1":
                due = True
                description = "Q1: important and urgent, so this is your first priority"
            else:
                due = False
                if planned_time:
                    due_time = (
                        _offset_time(planned_time, 60)
                        if quadrant == "Q3" else planned_time
                    )
                    if due_time:
                        due = current_minute == due_time.hour * 60 + due_time.minute
                        description = (
                            f"Q3: a later nudge after your planned time "
                            f"({due_time.strftime('%H:%M')})"
                            if quadrant == "Q3"
                            else f"Q2: your planned time ({due_time.strftime('%H:%M')})"
                        )
            if due:
                progress = (
                    f" Your logged progress is {completed:.0f} of {target:.0f} "
                    "minutes today."
                    if target > 0 else ""
                )
                add(
                    f"habit:{name.casefold()}",
                    "habit",
                    f"Ready for {name}? {description}.{progress}",
                )
        else:
            due_times = []
            if reminder_time:
                due_times.append(("custom", reminder_time))
            if suggested_time and (
                not reminder_time or suggested_time.hour != reminder_time.hour
            ):
                due_times.append(("learned", suggested_time))
            for source, due_time in due_times:
                if current_minute == due_time.hour * 60 + due_time.minute:
                    description = (
                        "your saved reminder" if source == "custom"
                        else f"your usual time from {suggestion['samples']} logged sessions"
                    )
                    progress = (
                        f" Your logged progress is {completed:.0f} of {target:.0f} "
                        "minutes today."
                        if target > 0 else ""
                    )
                    add(
                        f"habit:{name.casefold()}",
                        "habit",
                        f"Ready for {name}? It's {description}.{progress}",
                    )
                    break

    if sleep.get("sleep_end"):
        goal_hours = float(sleep.get("sleep_goal_hours", 8))
        bedtime = (
            _time_to_minutes(sleep["sleep_end"]) - int(goal_hours * 60)
        ) % (24 * 60)
        wind_down = (bedtime - 30) % (24 * 60)
        if current_minute == wind_down:
            if active_application:
                message = (
                    f"Wind-down time: you're using {active_application}. Save your work "
                    f"and consider closing it now to aim for lights-out at "
                    f"{_minutes_to_time(bedtime)} and your {goal_hours:g}-hour sleep goal."
                )
            else:
                message = (
                    f"Wind-down time. Start wrapping up and aim for lights-out at "
                    f"{_minutes_to_time(bedtime)} for your {goal_hours:g}-hour sleep goal."
                )
            add("sleep:wind-down", "sleep", message)

    if active_application:
        active_key = _app_key(active_application)
        matching_rows = [
            row for row in today_rows
            if _app_key(row["application_name"]) == active_key
        ]
        used_minutes = sum(float(row["usage_duration"]) for row in matching_rows)
        active_minutes = max(0.0, float(active_seconds)) / 60
        limit_row = next((
            row for row in matching_rows
            if float(row.get("usage_limit_minutes") or 0) > 0
            and used_minutes + active_minutes >= float(row["usage_limit_minutes"])
        ), None)
        if limit_row:
            limit = float(limit_row["usage_limit_minutes"])
            add(
                f"limit:{active_key}",
                "limit",
                f"You've reached your {limit:.0f}-minute limit for "
                f"{active_application}. Save anything important, then consider "
                "closing the app for today.",
            )
        elif active_minutes >= 45:
            add(
                f"break:{active_key}",
                "break",
                f"You've been using {active_application} continuously for about "
                f"{active_minutes:.0f} minutes. Consider a short screen break.",
            )
        elif regression_model is not None:
            for row in matching_rows:
                limit = float(row.get("usage_limit_minutes") or 0)
                if limit <= 0:
                    continue
                predicted = predict_usage(
                    regression_model, daily_records, today, row["application_name"]
                )
                if predicted > limit:
                    add(
                        f"prediction:{active_key}",
                        "prediction",
                        f"You're using {active_application}. Your Linear Regression estimate "
                        f"is {predicted:.0f} minutes today, above your {limit:.0f}-minute "
                        "limit. Consider wrapping up.",
                    )
                    break

    return reminders


def _app_key(name):
    normalized = name.strip().casefold()
    return normalized[:-4] if normalized.endswith(".exe") else normalized


def _parse_time(value):
    if not value:
        return None
    for pattern in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M:%S %p"):
        try:
            return datetime.strptime(value, pattern).time()
        except ValueError:
            pass
    return None


def _offset_time(value, minutes):
    total_minutes = value.hour * 60 + value.minute + minutes
    if total_minutes >= 24 * 60:
        return None
    return datetime.strptime(
        f"{total_minutes // 60:02d}:{total_minutes % 60:02d}", "%H:%M"
    ).time()


def _within_next_minutes(target, minutes):
    now = datetime.now().time()
    current_minute = now.hour * 60 + now.minute
    target_minute = target.hour * 60 + target.minute
    return (current_minute - target_minute) % (24 * 60) < minutes


def _time_to_minutes(value):
    parsed = _parse_time(value)
    if not parsed:
        return 0
    return parsed.hour * 60 + parsed.minute


def _minutes_to_time(value):
    value %= 24 * 60
    return f"{value // 60:02d}:{value % 60:02d}"


def _sleep_window_minutes(start, end):
    duration = _time_to_minutes(end) - _time_to_minutes(start)
    return duration if duration > 0 else duration + 24 * 60


def nighttime_usage_records(usage_rows, sleep, today=None):
    if not sleep.get("sleep_start") or not sleep.get("sleep_end"):
        return []
    today = today or datetime.now().date().isoformat()
    yesterday = (
        datetime.strptime(today, "%Y-%m-%d").date() - timedelta(days=1)
    ).isoformat()
    start_time = _parse_time(sleep["sleep_start"])
    end_time = _parse_time(sleep["sleep_end"])
    if not start_time or not end_time:
        return []
    crosses_midnight = start_time > end_time
    result = []
    for row in usage_rows:
        access = _parse_time(row.get("time_of_access", ""))
        if not access:
            continue
        if crosses_midnight:
            in_window = (
                row["date"] == yesterday and access >= start_time
            ) or (
                row["date"] == today and access <= end_time
            )
        else:
            in_window = row["date"] == today and start_time <= access <= end_time
        if in_window:
            result.append(row)
    return result
