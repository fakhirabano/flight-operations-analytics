"""Assess data quality, clean the flight records and calculate the KPIs.

Input:  flights_raw.csv, placed next to this script (see the README).
Output: a dated folder with quality checks, a cleaning log, KPI tables and flights_cleaned.csv.
"""
from pathlib import Path
from datetime import datetime
import pandas as pd
from common import arrival_eligible, comparable_months, DELAY_THRESHOLD_MIN, LATEST_POINTER

BASE_DIR = Path(__file__).resolve().parent
INPUT_FILE = BASE_DIR / "flights_raw.csv"

# Create new path while execution to avoid overwrite the previous outcome
run_time = datetime.now()
OUTPUT_DIR = BASE_DIR / f"clean_outputs_{run_time:%Y%m%d_%H%M%S_%f}"
OUTPUT_DIR.mkdir()

print("Loading dataset...")
df = pd.read_csv(INPUT_FILE, low_memory=False)
original_rows = len(df)

log = []

# append log
def record(action, affected_rows, reason):
    log.append({
        "run_id": f"{run_time:%Y%m%d_%H%M%S}",
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "action": action,
        "affected_rows": int(affected_rows),
        "reason": reason
    })


# ==================================================
# Data quality assessment
# ==================================================

print(f"\nRows: {len(df):,}")
print(f"Columns: {len(df.columns)}")
print("\nColumn names:")
print(df.columns.tolist())

# 1. Missing values
missing_report = pd.DataFrame({
    "missing_count": df.isna().sum(),
    "missing_percent": df.isna().mean() * 100
})

missing_report.to_csv(OUTPUT_DIR / "missing_values_before.csv")
print("\nMissing values:")
print(missing_report.to_string())

# 2. Full-row duplicates: check all original columns
duplicate_mask = df.duplicated()
duplicate_count = int(duplicate_mask.sum())
print(f"\nFull-row duplicates: {duplicate_count:,}")

# 3. Dates: explicitly use the format in this file
dates = pd.to_datetime(
    df["FL_DATE"],
    format="%Y-%m-%d",
    errors="coerce"
)

invalid_date_mask = df["FL_DATE"].notna() & dates.isna()

if invalid_date_mask.any():
    df.loc[invalid_date_mask, ["FL_DATE"]].to_csv(
        OUTPUT_DIR / "invalid_dates.csv",
        index=False
    )
    raise ValueError(
        f"{invalid_date_mask.sum():,} dates could not be parsed. "
        "Check FL_DATE format before continuing."
    )

print("\nDate range:", dates.min(), "to", dates.max())
print("Missing or invalid dates:", int(dates.isna().sum()))

year_counts = dates.dt.year.value_counts().sort_index()
year_counts.rename("sample_flight_count").to_csv(
    OUTPUT_DIR / "year_counts.csv"
)
print("\nRecords by year:")
print(year_counts)

# 4. Airline code-name consistency
airline_name_counts = (
    df.groupby("AIRLINE_CODE")["AIRLINE"].nunique()
)

airline_conflicts = airline_name_counts[
    airline_name_counts > 1
]

airline_conflicts.to_csv(
    OUTPUT_DIR / "airline_mapping_conflicts.csv"
)
print("\nAirline mapping conflicts:")
print(airline_conflicts)

# 5. Airport code-city consistency across BOTH roles
airport_pairs = pd.concat([
    df[["ORIGIN", "ORIGIN_CITY"]].rename(
        columns={"ORIGIN": "AIRPORT_CODE", "ORIGIN_CITY": "CITY"}
    ),
    df[["DEST", "DEST_CITY"]].rename(
        columns={"DEST": "AIRPORT_CODE", "DEST_CITY": "CITY"}
    )
], ignore_index=True).drop_duplicates()

city_counts = airport_pairs.groupby("AIRPORT_CODE")["CITY"].nunique()
conflict_codes = city_counts[city_counts > 1].index

airport_conflicts = airport_pairs[
    airport_pairs["AIRPORT_CODE"].isin(conflict_codes)
]

airport_conflicts.to_csv(
    OUTPUT_DIR / "airport_mapping_conflicts_before.csv",
    index=False
)
print("\nAirport mapping conflicts:")
print(airport_conflicts.to_string(index=False))

# 6. Status values
for column in ["CANCELLED", "DIVERTED", "CANCELLATION_CODE"]:
    counts = df[column].value_counts(dropna=False)
    counts.to_csv(OUTPUT_DIR / f"{column}_value_counts.csv")
    print(f"\n{column}:")
    print(counts)

status_issue_mask = (
    ~df["CANCELLED"].isin([0, 1]) | ~df["DIVERTED"].isin([0, 1]) | (df["CANCELLED"].eq(1) & df["DIVERTED"].eq(1))| (
        df["CANCELLED"].eq(1) & ~df["CANCELLATION_CODE"].isin(["A", "B", "C", "D"])
    ) | (
        df["CANCELLED"].eq(0) & df["CANCELLATION_CODE"].notna()
    )
)

df.loc[status_issue_mask].to_csv(
    OUTPUT_DIR / "status_records_for_review.csv",
    index=False
)

print("\nStatus/code records requiring review:",
      int(status_issue_mask.sum()))

# 7. Examine missing arrival delays by flight status
arrival_missing_by_status = (
    df.assign(ARR_DELAY_MISSING=df["ARR_DELAY"].isna())
    .groupby(["CANCELLED", "DIVERTED"])["ARR_DELAY_MISSING"]
    .agg(["size", "sum"])
    .rename(columns={"size": "rows", "sum": "missing_arr_delay"})
)

arrival_missing_by_status.to_csv(
    OUTPUT_DIR / "arrival_missing_by_status.csv"
)

# Unexpected missing arrival delay: neither cancelled nor diverted
review_mask = (
    df["CANCELLED"].eq(0)
    & df["DIVERTED"].eq(0)
    & df["ARR_DELAY"].isna()
)

df.loc[review_mask].to_csv(
    OUTPUT_DIR / "records_for_review.csv",
    index=False
)

print("\nMissing arrival delay on non-cancelled, non-diverted flights:",
      int(review_mask.sum()))

# 8. Numeric summaries: negative delays are valid early flights
numeric_columns = [
    "DEP_DELAY", "ARR_DELAY", "DISTANCE",
    "AIR_TIME", "ELAPSED_TIME", "CRS_ELAPSED_TIME"
]

df[numeric_columns].describe().to_csv(
    OUTPUT_DIR / "numeric_summary.csv"
)

for column in numeric_columns:
    print(f"Negative {column}: {int(df[column].lt(0).sum()):,}")

# 9. Examine delay-cause availability
cause_columns = [
    "DELAY_DUE_CARRIER",
    "DELAY_DUE_WEATHER",
    "DELAY_DUE_NAS",
    "DELAY_DUE_SECURITY",
    "DELAY_DUE_LATE_AIRCRAFT"
]

delay_group = pd.Series(
    "Missing arrival delay", index=df.index, dtype="string"
)

known_delay = df["ARR_DELAY"].notna()

delay_group.loc[known_delay & df["ARR_DELAY"].lt(15)] = "Below 15 min"
delay_group.loc[known_delay & df["ARR_DELAY"].ge(15)] = "15 min or more"

cause_availability = pd.crosstab(
    delay_group.rename("ARRIVAL_DELAY_GROUP"),
    df[cause_columns].notna().all(axis=1).rename("ALL_CAUSES_PRESENT")
)

cause_availability.to_csv(
    OUTPUT_DIR / "delay_cause_availability.csv"
)


# Additional checks

# Business-key duplicates are review candidates, not automatic deletions.
flight_key = ["FL_DATE", "AIRLINE_CODE", "FL_NUMBER", "ORIGIN", "DEST"]
key_duplicate_count = int(df.duplicated(subset=flight_key).sum())
df.loc[df.duplicated(subset=flight_key, keep=False)].to_csv(
    OUTPUT_DIR / "flight_key_records_for_review.csv", index=False
)
print("\nDuplicate flight keys (beyond first occurrence):", key_duplicate_count)

# Check both airline name and DOT identifier against airline code.
airline_mapping_counts = df.groupby("AIRLINE_CODE")[["AIRLINE", "DOT_CODE"]].nunique()
airline_mapping_counts.to_csv(OUTPUT_DIR / "airline_name_dot_mapping_counts.csv")
print("\nAirline name and DOT ID counts per code:")
print(airline_mapping_counts.to_string())

# Cities can legitimately have multiple airports: this is context, not an error.
city_airport_counts = airport_pairs.groupby("CITY")["AIRPORT_CODE"].nunique()
city_airport_counts[city_airport_counts > 1].to_csv(
    OUTPUT_DIR / "cities_with_multiple_airports.csv"
)
williston = df.loc[
    df["ORIGIN_CITY"].astype("string").str.strip().str.upper().eq("WILLISTON, ND")
].copy()
williston["PARSED_DATE"] = dates.loc[williston.index]
williston.groupby("ORIGIN")["PARSED_DATE"].agg(["min", "max", "count"]).to_csv(
    OUTPUT_DIR / "williston_airport_date_coverage.csv"
)

# Zero records do not prove an airline stopped operating.
airline_year_coverage = pd.crosstab(df["AIRLINE"], dates.dt.year)
airline_year_coverage.to_csv(OUTPUT_DIR / "airline_year_coverage.csv")
print("\nAirline coverage by year:")
print(airline_year_coverage.to_string())

# Explicit redundancy check.
expected_airline_dot = df["AIRLINE"] + ": " + df["AIRLINE_CODE"]
redundancy_mismatch_count = int(df["AIRLINE_DOT"].ne(expected_airline_dot).sum())
pd.DataFrame([{
    "column": "AIRLINE_DOT",
    "tested_expression": "AIRLINE + ': ' + AIRLINE_CODE",
    "matching_rows": len(df) - redundancy_mismatch_count,
    "mismatching_rows": redundancy_mismatch_count,
    "planned_action": "If fully redundant, omit from the normalized tables; keep in the cleaned file."
}]).to_csv(OUTPUT_DIR / "redundancy_check.csv", index=False)
print("\nAIRLINE_DOT redundancy mismatches:", redundancy_mismatch_count)

# Categorical consistency over time: does CANCELLATION_CODE mean the same thing every year?
# In this source, code D ("Security") is almost absent except in 2020, when it becomes a
# large share of cancellations - most likely COVID-era cancellations recorded under D.
# Treat D in 2020 as "pandemic/other", not as genuine security events, in later reports.
cancel_code_by_year = pd.crosstab(dates.dt.year.rename("YEAR"), df["CANCELLATION_CODE"])
cancel_code_by_year.to_csv(OUTPUT_DIR / "cancellation_code_by_year.csv")
print("\nCancellation codes by year:")
print(cancel_code_by_year.to_string())

pd.DataFrame([{
    "full_row_duplicates": duplicate_count,
    "duplicate_flight_keys_beyond_first": key_duplicate_count
}]).to_csv(OUTPUT_DIR / "duplicate_checks.csv", index=False)

# ==================================================
# Clean data and keep a dated log
# ==================================================

# Remove only exact duplicates, if any
df = df.loc[~duplicate_mask].copy()

record(
    "Remove exact full-row duplicates",
    duplicate_count,
    "Prevent double counting; compare all original columns."
)

# Store parsed dates without inventing replacements
df["FL_DATE"] = dates.loc[df.index]
# dates.loc[df.index] keeps the dates aligned with the rows left after removing duplicates

record(
    "Convert FL_DATE to datetime",
    df["FL_DATE"].notna().sum(),  #.notna(): has value = true
    "Use explicit year-month-day format; unparseable dates become NaT."
)

# Standardize city names while preserving original text
for column in ["ORIGIN_CITY", "DEST_CITY"]:
    original = df[column].astype("string")
    standardized = original.str.strip().str.upper()

    changed = (
        original.ne(standardized).fillna(False).sum()  #.ne():not equal
    )

    df[f"{column}_RAW"] = original
    df[column] = standardized

    record(
        f"Standardize {column}; preserve original in {column}_RAW",
        changed,
        "Remove surrounding spaces and use uppercase consistently."
    )

measurement_columns = [c for c in ["DEP_DELAY", "ARR_DELAY", "TAXI_OUT", "TAXI_IN",
                                     "AIR_TIME", "ELAPSED_TIME"] if c in df.columns]
record(
    "Retain original missing flight measurements",
    df[measurement_columns].isna().any(axis=1).sum(),
    "Do not replace unavailable flight measurements with zero; most belong to "
    "cancelled or diverted flights. (CANCELLATION_CODE is blank by design for "
    "operated flights, so it is not counted here.)"
)

record(
    "Retain negative delay values",
    (df["DEP_DELAY"].lt(0) | df["ARR_DELAY"].lt(0)).sum(),   #.lt(0):less than 0
    "Negative delay values represent early departure or arrival."
)

# Check airport mapping again AFTER standardization
airport_pairs_after = pd.concat([
    df[["ORIGIN", "ORIGIN_CITY"]].rename(
        columns={"ORIGIN": "AIRPORT_CODE", "ORIGIN_CITY": "CITY"}
    ),
    df[["DEST", "DEST_CITY"]].rename(
        columns={"DEST": "AIRPORT_CODE", "DEST_CITY": "CITY"}
    )
], ignore_index=True).drop_duplicates()

after_counts = (
    airport_pairs_after.groupby("AIRPORT_CODE")["CITY"].nunique()
)

remaining_conflicts = airport_pairs_after[
    airport_pairs_after["AIRPORT_CODE"].isin(
        after_counts[after_counts > 1].index
    )
]

remaining_conflicts.to_csv(
    OUTPUT_DIR / "airport_mapping_conflicts_after.csv",
    index=False
)

print("\nAirport mapping conflicts after cleaning:")
print(remaining_conflicts.to_string(index=False))


# ==================================================
# Derived attributes and KPI calculations
# ==================================================

df["YEAR"] = df["FL_DATE"].dt.year.astype("Int64")
df["MONTH"] = df["FL_DATE"].dt.month.astype("Int64")

df["ROUTE"] = (
    df["ORIGIN"].astype("string")
    + " -> "
    + df["DEST"].astype("string")
)

# KPI eligibility:
# valid date, not cancelled, not diverted, known arrival delay
eligible = df["FL_DATE"].notna() & arrival_eligible(df)  # shared rule, see common.py

df["ARRIVAL_KPI_ELIGIBLE"] = eligible

# Ineligible rows remain unknown, rather than "not delayed"
df["ARR_DELAY_15_FLAG"] = pd.Series(
    pd.NA, index=df.index, dtype="Int64"
)

df.loc[eligible, "ARR_DELAY_15_FLAG"] = (
    df.loc[eligible, "ARR_DELAY"].ge(DELAY_THRESHOLD_MIN).astype("int64")
)

record(
    "Add YEAR, MONTH, ROUTE, ARRIVAL_KPI_ELIGIBLE and ARR_DELAY_15_FLAG",
    len(df),
    "Support reporting; arrival KPI excludes cancelled, diverted "
    "and missing-arrival-delay records."
)


def summarize(data):
    valid_status = data["CANCELLED"].isin([0, 1])
    arrival_eligible = data["ARRIVAL_KPI_ELIGIBLE"]

    return pd.Series({
        "sample_flight_count": len(data),
        "cancelled_flight_count": int(data["CANCELLED"].eq(1).sum()),
        "cancellation_denominator": int(valid_status.sum()),
        "cancellation_rate_pct":
            data.loc[valid_status, "CANCELLED"].mean() * 100,
        "arrival_kpi_denominator": int(arrival_eligible.sum()),
        "arrival_delay_rate_pct":
            data.loc[arrival_eligible, "ARR_DELAY_15_FLAG"].mean() * 100,
        "average_arrival_delay_min":
            data.loc[arrival_eligible, "ARR_DELAY"].mean()
    })


overall = summarize(df)
overall.to_csv(OUTPUT_DIR / "overall_kpis.csv")
print("\nOverall KPIs:")
print(overall)

# Comparable period: Jan to the last month of the final year (Aug for this source)
last_month = comparable_months(df["FL_DATE"].max())
month_names = f"Jan-{df['FL_DATE'].max():%b}"
comparable = df[df["MONTH"].between(1, last_month)]

annual_rows = []
for year, group in comparable.groupby("YEAR"):
    row = summarize(group).to_dict()
    row["YEAR"] = int(year)
    annual_rows.append(row)

pd.DataFrame(annual_rows).to_csv(
    OUTPUT_DIR / f"annual_kpis_{month_names.lower().replace('-', '_')}.csv",
    index=False
)

# Explain the KPI definitions in a separate output
definitions = [
    {
        "item": "Cancellation rate",
        "definition": "Cancelled flights / flights with valid "
                      "0-or-1 cancellation status * 100"
    },
    {
        "item": "Arrival delay rate",
        "definition": "Eligible flights with ARR_DELAY >= 15 / "
                      "all eligible arrival flights * 100"
    },
    {
        "item": "Average arrival delay",
        "definition": "Mean ARR_DELAY across eligible arrival flights; "
                      "negative early-arrival values are included"
    },
    {
        "item": "Comparable annual period",
        "definition": f"{month_names} in each year because the input "
                      f"ends on {df['FL_DATE'].max():%B %d, %Y}"
    },
    {
        "item": "Planned entities",
        "definition": "Airlines, Airports, Flight Records, "
                      "Cancellation Reasons and Metadata; "
                      "normalized separately"
    }
]

pd.DataFrame(definitions).to_csv(
    OUTPUT_DIR / "kpi_and_model_definitions.csv",
    index=False
)

# Save outputs; input file remains intact
print("\nCleaning log:")
print(pd.DataFrame(log).to_string(index=False))

pd.DataFrame(log).to_csv(
    OUTPUT_DIR / "cleaning_log.csv",
    index=False
)

pd.DataFrame({
    "missing_count": df.isna().sum(),
    "missing_percent": df.isna().mean() * 100
}).to_csv(OUTPUT_DIR / "missing_values_after.csv")

print("\nSaving cleaned dataset...")
df.to_csv(
    OUTPUT_DIR / "flights_cleaned.csv",
    index=False,
    date_format="%Y-%m-%d"
)

# Record where the newest cleaned file is, so both reports find it with no --input.
# Dated folders are kept, so earlier runs are never overwritten.
cleaned_path = OUTPUT_DIR / "flights_cleaned.csv"
(BASE_DIR / LATEST_POINTER).write_text(
    str(cleaned_path.relative_to(BASE_DIR)), encoding="utf-8"
)

print(f"\nOriginal rows: {original_rows:,}")
print(f"Cleaned rows: {len(df):,}")
print("Output folder:", OUTPUT_DIR)
print(f"Both reports will now use this file by default (see {LATEST_POINTER}).")