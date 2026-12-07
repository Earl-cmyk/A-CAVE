"""The two permitted models: Linear Regression and Decision Tree Classification."""

from collections import Counter

from data_cleaner import normalize_application_name
from data_wrangler import make_regression_dataset


QUADRANTS = {
    "Q1": "Important + Urgent — DO FIRST",
    "Q2": "Important + Not Urgent — SCHEDULE",
    "Q3": "Not Important + Urgent — DELEGATE / LIMIT",
    "Q4": "Not Important + Not Urgent — REDUCE / ELIMINATE",
}


def quadrant_from_ratings(importance, urgency):
    important = int(importance) >= 3
    urgent = int(urgency) >= 3
    if important and urgent:
        return "Q1"
    if important:
        return "Q2"
    if urgent:
        return "Q3"
    return "Q4"


def train_linear_regression(daily_records):
    distinct_days = {row["date"] for row in daily_records}
    if len(daily_records) < 3 or len(distinct_days) < 2:
        return None, {
            "reason": "At least 3 real daily app records spanning 2 or more dates are needed."
        }
    try:
        from sklearn.linear_model import LinearRegression
        from sklearn.metrics import mean_absolute_error, mean_squared_error
    except ImportError as error:
        return None, {"reason": f"scikit-learn is unavailable: {error}"}

    features, targets = make_regression_dataset(daily_records)
    model = LinearRegression()
    model.fit(features, targets)
    fitted = model.predict(features)
    mae = mean_absolute_error(targets, fitted)
    rmse = mean_squared_error(targets, fitted) ** 0.5
    return model, {
        "mae": float(mae),
        "rmse": float(rmse),
        "samples": len(targets),
        "evaluation": "training data; small personal datasets are not split",
    }


def train_decision_tree(daily_records):
    rated = [
        row for row in daily_records
        if row.get("importance_level") and row.get("urgency_level")
    ]
    labels = [
        quadrant_from_ratings(row["importance_level"], row["urgency_level"])
        for row in rated
    ]
    if len(rated) < 4:
        return None, {"reason": "Rate at least 4 application-days to train the Decision Tree."}
    if len(set(labels)) < 2:
        return None, {"reason": "At least 2 different Eisenhower categories are needed to train the Decision Tree."}
    try:
        from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score
        from sklearn.tree import DecisionTreeClassifier
    except ImportError as error:
        return None, {"reason": f"scikit-learn is unavailable: {error}"}

    features = [
        [
            int(row["importance_level"]),
            int(row["urgency_level"]),
            float(row["usage_duration"]),
            float(row.get("access_frequency") or 0),
        ]
        for row in rated
    ]
    model = DecisionTreeClassifier(max_depth=4, random_state=42)
    model.fit(features, labels)
    predictions = model.predict(features)
    return model, {
        "accuracy": float(accuracy_score(labels, predictions)),
        "precision": float(precision_score(labels, predictions, average="macro", zero_division=0)),
        "recall": float(recall_score(labels, predictions, average="macro", zero_division=0)),
        "f1": float(f1_score(labels, predictions, average="macro", zero_division=0)),
        "samples": len(labels),
        "categories": dict(Counter(labels)),
        "evaluation": "training data; small personal datasets are not split",
    }


def predict_application_class(model, importance, urgency, duration, frequency):
    prediction = model.predict([[
        int(importance), int(urgency), float(duration), float(frequency or 0)
    ]])[0]
    return prediction, QUADRANTS[prediction]


def predict_usage(model, history, target_date, application_name):
    from datetime import datetime

    app_records = [
        row for row in history
        if normalize_application_name(row["application_name"]) == normalize_application_name(application_name)
        and row["date"] < target_date
    ]
    app_records.sort(key=lambda row: row["date"])
    previous_usage = float(app_records[-1]["usage_duration"]) if app_records else 0.0
    previous_frequency = float(app_records[-1].get("access_frequency") or 0) if app_records else 0.0
    features = [[previous_usage, previous_frequency, float(datetime.strptime(target_date, "%Y-%m-%d").weekday())]]
    return max(0.0, float(model.predict(features)[0]))
