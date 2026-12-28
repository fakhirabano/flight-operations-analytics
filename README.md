# Flight Operations Analytics

**Why did more US flights arrive late in 2023, even though fewer were cancelled?** This project answers that with 3 million flight records from January 2019 to August 2023. It covers the full path from raw data to an interactive executive scorecard.

Group project by a team of six for the Data Management and Visualization course, Applied AI Solutions Development, George Brown Polytechnic, 2026. Maple Sky Analytics is a fictional company created for the course.

![Executive scorecard: arrival delay rate 23.03% and rising, cancellation rate 1.68% and falling, average delay 9.37 minutes](images/scorecard.png)

## Key findings

January to August 2023, compared with the same months of 2022:

- **Punctuality got worse.** The arrival delay rate rose from 21.84% to 23.03%, and the average delay grew from 7.69 to 9.37 minutes.
- **Cancellations improved,** falling from 2.92% to 1.68%.
- **The increase was uneven.** Five of the eight months got worse, and July, January and March made up 82.8% of their combined rise. The other three improved.
- **Late-arriving aircraft and air traffic system delays stood out.** In a sample of 100,000 flights, they accounted for 92.3% of the rise in delay minutes per flight.
- **A data quality trap:** most 2020 cancellations are coded "Security". They were almost certainly pandemic cancellations.

![Arrival delay rate by month, 2022 against 2023, with the widest gap in July](images/delay-rate-by-month.png)

![Pareto chart of the rise in delay minutes by cause, led by late-arriving aircraft](images/delay-causes-pareto.png)

## My role

- **Airline analysis:** analyzed arrival delay rates by airline.
- **Code refinement:** reviewed and refined the team's Python code to get the dashboards working, so that cleaning, dashboard and scorecard share one set of KPI definitions and input checks.
- **Team work:** contributed across the exercises and the final project.

![Arrival delay rate for 18 airlines, from about 13% for Endeavor Air (9E) to 27% for JetBlue (B6)](images/airline-delay-rate.png)

Airlines fly different routes, and some are missing in certain years, so this chart is a starting point for questions, not a ranking of quality.

## How it works

```mermaid
flowchart LR
    A[Raw CSV<br/>3 million flights] --> B[clean_data.py<br/>quality checks, cleaning log]
    B --> C[Cleaned data]
    C --> D[operational_dashboard.py<br/>6 charts for managers]
    C --> E[executive_scorecard.py<br/>4 KPIs, what-if targets]
    F[common.py<br/>shared KPI rules] -.-> B
    F -.-> D
    F -.-> E
```

| Stage | What it does |
|---|---|
| **Clean** | Checks missing values, duplicates, dates and codes, then writes a dated log of every change |
| **Dashboard** | Six Matplotlib charts for operations managers, exported as images and a PDF |
| **Scorecard** | A Dash app for executives, with yearly and quarterly comparisons and sliders to test delay and cancellation targets |

![KPI history from 2019 to 2023, with improvements in green and declines in red](images/kpi-history.png)

The [data notes](docs/data-quality-and-model.md) cover the quality findings, KPI definitions and data model.

## Repository contents

```
src/
  common.py                   Shared KPI rules, input checks and titles
  clean_data.py               Quality checks, cleaning log and KPI tables
  operational_dashboard.py    Six charts
  executive_scorecard.py      Interactive scorecard
docs/
  data-quality-and-model.md   Quality findings, KPIs and data model
images/                       Charts and screenshots
requirements.txt              Python packages
```

## Run it

1. Install the packages: `pip install -r requirements.txt`
2. Download the 3 million flight sample from the [Flight Delay and Cancellation Dataset](https://www.kaggle.com/datasets/patrickzel/flight-delay-and-cancellation-dataset-2019-2023) on Kaggle. Save it as `src/flights_raw.csv`.
3. In the `src` folder, run:

```
python clean_data.py
python operational_dashboard.py
python executive_scorecard.py
```

4. Open http://127.0.0.1:8050 to use the scorecard.

The charts on this page come from the original coursework, so the current dashboard script produces slightly different versions. The scripts for the monthly and delay-cause analysis and for the normalized workbook are not included.

## Limitations

- The data is historical and ends in August 2023. It does not describe current performance.
- Delay causes are recorded by the airlines, and they show where delays grew, not why.
- The delay-cause result comes from a sample and has not been confirmed on the full data.
- The dataset has no aircraft schedules, crew or gate records, which would be needed to confirm a root cause.

## Use of AI tools

I used AI tools to help refine the team's Python code, resolve errors and work through bottlenecks, and to prepare this documentation. I reviewed the results and take responsibility for my contributions.
