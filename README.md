# A-CAVE

A-CAVE is a Windows desktop app for reviewing screen time, setting app limits, organizing habits with the Eisenhower Matrix, and getting reminders from a small on-screen robot.

## What the app's "AI" does

A-CAVE uses two local scikit-learn models. It does not use a chat-generating AI or send your data to an online AI service.

| Model | What it uses | What it predicts |
|---|---|---|
| Linear Regression | An app's previous recorded usage, previous launch count, and the target day's weekday | Estimated minutes for that app on a target day |
| Decision Tree | Importance, urgency, recorded app usage, and launch count | An Eisenhower category: Q1, Q2, Q3, or Q4 |

The Decision Tree's training categories are calculated from the importance and urgency ratings. It classifies those ratings; it does not decide what is important to you.

The app also estimates reminder times from recorded clock times. These are simple history-based estimates, not predictions from either scikit-learn model:

- **App-use time:** the most common first-use hour from at least two earlier recorded days.
- **Habit time:** the most common completion hour from at least two logged habit activities.

Predictions are estimates, not measurements or guarantees. The models are retrained when A-CAVE refreshes its data.

## Important note about the current datasets

The weekly CSV files in `data\raw\` are combined into one dataset. The processing code groups records by **date and application name** and adds their usage together. It does not keep a separate person identifier.

That means records from different weekly files can be combined as if they describe the same pool of app use. Forecasts trained on these mixed files are not reliable estimates of one person's actual screen time. For personal results, import real exports for one person and avoid mixing them with other people's files.

## How data is processed

1. **Import:** Choose a CSV with **Import usage CSV**. A-CAVE appends its rows to `data\raw\screen_time_data.csv`. Copying a weekly CSV into `data\raw\` alone does not import it; use the app's import button.
2. **Clean:** A-CAVE normalizes dates and numeric fields, rejects rows without a usable application, date, or non-negative duration, and removes duplicate records. The bundled demo file `sample_data.csv` is excluded from analysis.
3. **Build daily records:** Valid rows are grouped by date and normalized app name. Usage minutes and known launch counts are summed. Each app-day record also gets its weekday and previous recorded app-day usage and launch count.
4. **Train:** The models use app-day records from the most recent 14 calendar days, including today. Models are trained in memory whenever A-CAVE refreshes; they are not saved as model files.
5. **Show results:** The dashboard, data explorer, application list, and robot use the cleaned records and model outputs.

Generated files:

- `data\raw\screen_time_data.csv` - combined imported and locally tracked records.
- `data\processed\cleaned_screen_time.csv` - validated individual records.
- `data\processed\daily_usage.csv` - aggregated app-day features and model inputs.
- `data\processed\daily_exports\` - per-day CSVs for observed dates in the recent window. Older exports may remain in this folder.
- `data\processed\habit_activities.csv` - validated logged habit completions.
- `data\logs\` - collection and application logs.

## What the models actually predict

### Daily app minutes

Linear Regression estimates one app's usage duration for a target day. Its features are:

- The app's previous recorded daily usage in minutes.
- The app's previous recorded launch count.
- The target date's weekday.

The model does **not** predict which apps you will open, measure current use, or forecast your whole day directly. The dashboard can display estimates for several apps; those estimates may be added together elsewhere for a daily forecast.

### Eisenhower category

Importance and urgency use a 1-5 scale. Ratings of 3-5 count as high; ratings of 1-2 count as low.

| Category | Meaning | Typical action |
|---|---|---|
| Q1 | Important and urgent | Do first |
| Q2 | Important, not urgent | Schedule |
| Q3 | Not important, urgent | Delegate or limit |
| Q4 | Not important or urgent | Reduce or eliminate |

The Tree needs at least four rated app-day records and at least two different categories before it can train.

### Reminder timing

- An app-limit popup is scheduled for an app's usual first-use hour when there are at least two earlier recorded days **and** the usage forecast is above a daily limit you saved for that app.
- A Q1 habit reminder appears promptly if the habit's daily target is incomplete.
- A Q2 reminder uses its saved reminder time, or its learned completion hour.
- A Q3 reminder uses its saved or learned time plus one hour.
- A Q4 habit gets no automatic popup.
- Q2 and Q3 need a saved time or at least two logged completions. A-CAVE does not invent a time when there is not enough history.

The app checks for reminders regularly. Popups can be dismissed or snoozed for 10 minutes.

## Model accuracy and limits

The current code calculates regression error and Tree scores on the same records used to train each model. These are **training-set metrics**, not results from an independent test set, so they can look better than real-world accuracy. Small or mixed datasets can produce weak or misleading forecasts.

A-CAVE needs at least three app-day records across two or more dates to train Linear Regression. If there is not enough data, or scikit-learn is unavailable, the app shows why that model was not trained.

## Importing a CSV

The importer accepts different header names, including spaces, capitalization, and the legacy `lv date` heading.

Required data:

- Application name: `application_name`, `app_name`, `application`, `app`, or `process_name`.
- Duration in minutes: `usage_duration`, `duration_minutes`, `minutes_used`, `duration`, or `total_time`. Alternatively, use an explicitly named seconds column such as `duration_seconds` or `usage_seconds`.
- A date (`date`, `usage_date`, `day`, or `lv date`) or a timestamp (`timestamp`, `datetime`, or similar).

Recommended optional columns:

- `time_of_access` (also `access_time`, `start_time`, or `session_start`) for predicted app-use times.
- `access_frequency` (also `launches`, `opens`, or `launch_count`).
- `importance_level` and `urgency_level` (values 1-5).
- `habit_name`, `habit_target`, `actual_activity`, `sleep_start`, and `sleep_end`.

A timestamp can supply the date and access time. A valid date and duration are needed for a row to remain in the cleaned dataset. Re-importing a CSV appends its records again; avoid importing the same file repeatedly.

## Install and start

From the project folder in PowerShell:

```powershell
py -m pip install -r requirements.txt
py acave.py
```

The requirements file installs scikit-learn. The desktop interface uses Python's built-in Tkinter library.

## Build the Windows desktop app

On Windows, run `build.bat` from the project folder. It installs the build requirements and creates the one-folder application at `dist\A-CAVE\A-CAVE.exe`.

The packaged app stores writable data in `%LOCALAPPDATA%\A-CAVE`. On first launch it copies the bundled datasets there only when a corresponding file does not already exist. Existing user data is not overwritten.

## App tutorial

### 1. Dashboard

The Dashboard summarizes recorded screen time for today and shows recent daily totals and available app-use estimates. Estimates are based on the imported and tracked data, not live OS history.

### 2. Import your data

1. Click **Import usage CSV** in the top bar.
2. Choose a CSV export with the required application, duration, and date or timestamp fields.
3. A-CAVE imports and refreshes the cleaned data and models.

You can also click **Add observation** to enter one app-use observation manually.

### 3. Explore data and predictions

Open **Data & predictions** to review app-day records and available forecasts. The **Applications** tab lists recorded usage, ratings, categories, recommendations, and estimates.

To set a category rating or limit:

1. Select an application row.
2. Click **Rate selected application**.
3. Set importance and urgency from 1-5. Optionally enter a daily usage limit in minutes.
4. Save. The app refreshes the ratings, models, and recommendations.

### 4. Set up habits

1. Open **Habits & sleep** and click **Add / edit habit**.
2. Enter a habit name, daily target, importance, and urgency. A rating of 3 or higher is considered high.
3. Optionally enter a reminder note and a reminder time.
4. Save.

To change an existing habit, select its row before clicking **Add / edit habit**. To help A-CAVE learn a habit time, click **Log habit activity** after completing it. Two or more timed logs are needed for a learned suggestion.

### 5. Set a sleep schedule

In **Habits & sleep**, click **Set sleep schedule** and enter your sleep time, wake time, and goal. This is a schedule you provide; A-CAVE does not measure sleep.

### 6. Use the Robot buddy

Open **Robot buddy** to see a data-based check-in. **Check in with me** refreshes its message, and **Test pop-up** demonstrates the popup. Scheduled reminders appear automatically when their conditions are met.

### 7. Control tracking

On Windows, A-CAVE starts foreground tracking when the app opens. It records the foreground process/app name and duration locally, checkpoints roughly once a minute, and pauses recording after two minutes without input. Use **Pause tracking** or **Resume tracking** in the top bar to control it. Closing A-CAVE stops the tracker.

Windows does not provide A-CAVE with a supported historical per-app screen-time report. Tracking starts from when A-CAVE is open; it cannot backfill earlier days. The tracker records app/process names, not screenshots or the contents of your windows.

## Run the tests

From the project folder:

```powershell
py -m unittest discover -s tests -v
```
