"""Maple Sky Analytics (fictional company) - shared definitions.

One source of truth for report titles, KPI eligibility and input validation, so the
cleaning script, the operational dashboard and the executive scorecard cannot drift apart.
"""
from pathlib import Path
import pandas as pd

# ---- Report titles ----
OPERATIONAL_REPORT_TITLE = "Maple Sky Analytics | Flight Operations Dashboard"
EXECUTIVE_REPORT_TITLE = "Airline Performance: KPI Analysis and Interactive Dashboard"

DATE_FORMAT = "%Y-%m-%d"
DELAY_THRESHOLD_MIN = 15   # BTS definition of a delayed arrival
CHUNK_SIZE = 100_000

# Column names used by both reports.
FLIGHT_COLUMNS = ["FL_DATE", "AIRLINE", "AIRLINE_CODE", "ORIGIN", "CANCELLED",
                  "DIVERTED", "ARR_DELAY", "DISTANCE"]


def arrival_eligible(frame):
    """KPI eligibility used everywhere: not cancelled, not diverted, known arrival delay."""
    return frame["CANCELLED"].eq(0) & frame["DIVERTED"].eq(0) & frame["ARR_DELAY"].notna()


def validate_chunk(chunk):
    """Fail loudly instead of silently producing wrong KPIs. Returns parsed dates."""
    dates = pd.to_datetime(chunk["FL_DATE"], format=DATE_FORMAT, errors="coerce")
    if dates.isna().any():
        raise ValueError("Missing/invalid FL_DATE: use the cleaned data (YYYY-MM-DD).")
    for col in ["CANCELLED", "DIVERTED"]:
        if not chunk[col].isin([0, 1]).all():
            raise ValueError(f"Invalid {col} values: inspect the data quality output.")
    if "ARR_DELAY" in chunk:
        delay = pd.to_numeric(chunk["ARR_DELAY"], errors="coerce")
        if (chunk["ARR_DELAY"].notna() & delay.isna()).any():
            raise ValueError("ARR_DELAY contains non-numeric values.")
    return dates


def _aligned_flights(xlsx_path):
    """Join the normalized tables (one Excel tab per table) back into one
    flight-level view with the same column names as the cleaned CSV."""
    book = pd.ExcelFile(xlsx_path)
    flight = pd.read_excel(book, "FLIGHT")
    airline = pd.read_excel(book, "AIRLINE")
    airport = pd.read_excel(book, "AIRPORT")[["airport_id", "airport_code"]]
    view = (flight
            .merge(airline, on="airline_id", how="left", validate="many_to_one")
            .merge(airport.rename(columns={"airport_id": "origin_airport_id", "airport_code": "ORIGIN"}),
                   on="origin_airport_id", how="left", validate="many_to_one"))
    if view["airline_code"].isna().any() or view["ORIGIN"].isna().any():
        raise ValueError("Aligned workbook has FLIGHT rows without a matching AIRLINE/AIRPORT key.")
    return pd.DataFrame({
        "FL_DATE": pd.to_datetime(view["flight_date"]).dt.strftime(DATE_FORMAT),
        "AIRLINE": view["airline_name"],
        "AIRLINE_CODE": view["airline_code"],
        "ORIGIN": view["ORIGIN"],
        "CANCELLED": view["cancelled"],
        "DIVERTED": view["diverted"],
        "ARR_DELAY": view["arr_delay"],
        "DISTANCE": view["distance"],
    })


def iter_flight_chunks(path, columns, chunk_size=CHUNK_SIZE):
    """Yield flight records in chunks from either the cleaned CSV
    or the normalized workbook."""
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xls"):
        frame = _aligned_flights(path)[columns]
        for start in range(0, len(frame), chunk_size):
            yield frame.iloc[start:start + chunk_size]
    else:
        yield from pd.read_csv(path, usecols=columns, chunksize=chunk_size)


LATEST_POINTER = "latest_cleaned_dataset.txt"  # written by clean_data.py after every run


def default_input(project_dir):
    """Where the reports look when no --input is given:
    1) the newest cleaned file, recorded by clean_data.py in latest_cleaned_dataset.txt;
    2) otherwise flights_cleaned.csv placed next to the scripts."""
    project_dir = Path(project_dir)
    pointer = project_dir / LATEST_POINTER
    if pointer.is_file():
        target = Path(pointer.read_text(encoding="utf-8").strip())
        if not target.is_absolute():
            target = project_dir / target
        if target.is_file():
            return target
        print(f"WARNING: {LATEST_POINTER} points to a missing file: {target}")
    return project_dir / "flights_cleaned.csv"


def comparable_months(last_date):
    """Months 1..N used for like-for-like annual comparisons, where N is the last month
    of the final year (the source ends on 2023-08-31, so N = 8)."""
    return int(pd.Timestamp(last_date).month)
