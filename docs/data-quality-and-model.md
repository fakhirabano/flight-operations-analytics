# Data quality and data model

## Data quality findings

The raw file has 3,000,000 flight records and 32 columns.

| Check | Finding | Rows | Action |
|---|---|---:|---|
| Missing values | Blank arrival details on cancelled and diverted flights | Expected | Keep blank, never fill with zero |
| Missing values | Values that should be there but are not | 16 | Leave out of delay KPIs |
| Duplicates | Full-row and same-flight duplicates | 0 | None needed |
| Inconsistency | Cancellation code D ("Security") used for COVID-19 cancellations | 23,858 | Label separately |
| Inconsistency | Concord, NC spelled two ways | 284 | Standardize city names |
| Inconsistency | Williston, ND changed airport code in October 2019 | 490 | Analyze by airport code |
| Coverage | Data for 2023 ends on August 31 | - | Compare January to August in every year |
| Redundancy | Airline and city names repeated on every row | 3,000,000 | Move to separate tables |

**The most useful finding was code D.** It covers 30.9% of all cancellations, far too many for real security events. Of those, 97.7% fall between March and May 2020, and none are in 2019. Read without that context, the data would suggest a security crisis.

## KPI definitions

An **eligible arrival** was not cancelled, was not diverted, and has a recorded arrival delay. Every script uses the same rule, defined once in `src/common.py`.

| KPI | Definition | All data |
|---|---|---:|
| Arrival delay rate | Eligible arrivals 15 or more minutes late / eligible arrivals | 18.32% |
| Cancellation rate | Cancelled flights / flights with a valid status | 2.64% |
| Average arrival delay | Total arrival delay minutes / eligible arrivals. Early arrivals count as negative | 4.26 min |
| Year-over-year improvement | Last year's arrival delay rate minus this year's | by year |

Rates are always calculated from summed counts, never by averaging percentages.

## Data model

The model has seven tables in third normal form: two master tables, two reference tables, two transaction tables and a metadata table.

![Entity-relationship diagram with airline, airport, flight, delay cause, cancellation and metadata tables](../images/data-model.png)

The normalized workbook holds a random sample of 100,000 flights, so that it fits within Excel's row limit. The delay-cause analysis uses that sample. All other results use the full 3,000,000 records.

## Governance

The project also produced a governance framework covering data quality, storage and operations, and document management. It defines who owns each KPI, how reports are checked before release, and how earlier versions are kept.
