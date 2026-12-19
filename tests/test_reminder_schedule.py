import unittest
from datetime import datetime

from recommendation_engine import predicted_app_access_time, scheduled_reminders


class FixedPredictionModel:
    def __init__(self, value):
        self.value = value

    def predict(self, features):
        return [self.value for _ in features]


class ReminderScheduleTests(unittest.TestCase):
    def test_app_access_time_uses_prior_days_and_needs_two_samples(self):
        records = [
            {"date": "2026-12-17", "application_name": "Browser", "time_of_access": "20:40"},
            {"date": "2026-12-18", "application_name": "browser.exe", "time_of_access": "20:05"},
            {"date": "2026-12-19", "application_name": "Browser", "time_of_access": "08:00"},
        ]

        prediction = predicted_app_access_time(records, "Browser", "2026-12-19")
        self.assertEqual(prediction, {
            "time": "20:00",
            "samples": 2,
            "basis": "most common first-use hour",
        })
        self.assertIsNone(
            predicted_app_access_time(records[:1], "Browser", "2026-12-19")
        )

    def test_limited_app_warning_appears_at_predicted_use_time(self):
        records = [
            {
                "date": day,
                "application_name": "Browser",
                "time_of_access": access_time,
                "usage_duration": "80",
                "access_frequency": "3",
                "previous_usage": "70",
                "previous_frequency": "2",
                "usage_limit_minutes": "60",
            }
            for day, access_time in (
                ("2026-12-17", "20:30"),
                ("2026-12-18", "20:45"),
            )
        ]

        due = scheduled_reminders(
            records, FixedPredictionModel(90), [], {}, [], None, 0,
            datetime(2026, 12, 19, 20, 0),
        )
        self.assertEqual([item["kind"] for item in due], ["prediction"])
        self.assertIn("usually start using Browser around 20:00", due[0]["message"])

        not_due = scheduled_reminders(
            records, FixedPredictionModel(90), [], {}, [], None, 0,
            datetime(2026, 12, 19, 20, 1),
        )
        self.assertEqual(not_due, [])

    def test_habit_quadrants_control_reminder_time(self):
        cases = (
            (
                {"name": "Q1", "target_minutes": "30", "importance_level": "5", "urgency_level": "5"},
                "2026-12-19 09:00",
                True,
            ),
            (
                {"name": "Q2", "target_minutes": "30", "importance_level": "5", "urgency_level": "1", "reminder_time": "10:00"},
                "2026-12-19 10:00",
                True,
            ),
            (
                {"name": "Q3", "target_minutes": "30", "importance_level": "1", "urgency_level": "5", "reminder_time": "10:00"},
                "2026-12-19 11:00",
                True,
            ),
            (
                {"name": "Q4", "target_minutes": "30", "importance_level": "1", "urgency_level": "1", "reminder_time": "10:00"},
                "2026-12-19 10:00",
                False,
            ),
            (
                {"name": "No target", "target_minutes": "0", "importance_level": "5", "urgency_level": "5"},
                "2026-12-19 10:00",
                False,
            ),
        )

        for habit, current_time, should_remind in cases:
            with self.subTest(habit=habit["name"]):
                reminders = scheduled_reminders(
                    [], None, [habit], {}, [], None, 0,
                    datetime.strptime(current_time, "%Y-%m-%d %H:%M"),
                )
                self.assertEqual(bool(reminders), should_remind)

    def test_habit_times_are_learned_and_q3_is_delayed(self):
        activities = [
            {"date": "2026-12-17", "habit_name": "Read", "actual_activity": 20, "habit_time": "18:10"},
            {"date": "2026-12-18", "habit_name": "Read", "actual_activity": 25, "habit_time": "18:45"},
        ]
        q2 = {
            "name": "Read",
            "target_minutes": "30",
            "importance_level": "5",
            "urgency_level": "1",
        }
        q3 = {
            "name": "Read",
            "target_minutes": "30",
            "importance_level": "1",
            "urgency_level": "5",
        }

        planned = scheduled_reminders(
            [], None, [q2], {}, activities, None, 0,
            datetime(2026, 12, 19, 18, 0),
        )
        delayed = scheduled_reminders(
            [], None, [q3], {}, activities, None, 0,
            datetime(2026, 12, 19, 19, 0),
        )
        self.assertIn("Q2: your planned time (18:00)", planned[0]["message"])
        self.assertIn("Q3: a later nudge", delayed[0]["message"])


if __name__ == "__main__":
    unittest.main()
