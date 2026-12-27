"""Operational dashboard: six visualizations of flight delays and cancellations.

Install: python -m pip install -r requirements.txt
Run:     python operational_dashboard.py      (uses the newest cleaned file automatically)
   or:   python operational_dashboard.py --input "C:/path/flights_cleaned.csv"
Output:  a dated folder with six PNG charts, a combined PDF and supporting CSVs.
"""
from pathlib import Path
import argparse
from datetime import datetime
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

from common import (OPERATIONAL_REPORT_TITLE, DELAY_THRESHOLD_MIN, FLIGHT_COLUMNS,
                           arrival_eligible, iter_flight_chunks, validate_chunk, default_input)

SCATTER_SIZE = 15_000
MIN_AIRPORT_FLIGHTS = 1_000  # chosen display threshold, not a fixed rule
BINS = np.arange(-120, 361, 10)
BLUE, ORANGE, GRAY = '#2563a6', '#ba5b37', '#64748b'


# ---------------------------------------------------------------------------
# Data preparation (shared by all six visuals)
# ---------------------------------------------------------------------------
def aggregate(input_path):
    """Single chunked pass; keeps only small aggregates in memory."""
    rng = np.random.default_rng(42)
    months, airlines, airports, names = [], [], [], {}
    scatter = pd.DataFrame({'DISTANCE': pd.Series(dtype='float64'),
                            'ARR_DELAY': pd.Series(dtype='float64'),
                            'priority': pd.Series(dtype='float64')})
    histogram = np.zeros(len(BINS) - 1, dtype=np.int64)
    total = cancelled = eligible_n = delayed_n = outside_hist = 0
    delay_sum = 0.0
    start = end = None

    for chunk in iter_flight_chunks(input_path, FLIGHT_COLUMNS):
        dates = validate_chunk(chunk)
        start = dates.min() if start is None else min(start, dates.min())
        end = dates.max() if end is None else max(end, dates.max())
        eligible = arrival_eligible(chunk)
        valid = chunk.loc[eligible].copy()
        valid['PERIOD'] = dates.loc[eligible].dt.to_period('M').astype(str)
        valid['DELAYED'] = valid.ARR_DELAY.ge(DELAY_THRESHOLD_MIN).astype(int)
        total += len(chunk)
        cancelled += int(chunk.CANCELLED.eq(1).sum())
        eligible_n += len(valid)
        delayed_n += int(valid.DELAYED.sum())
        delay_sum += float(valid.ARR_DELAY.sum())
        names.update(chunk.drop_duplicates('AIRLINE_CODE').set_index('AIRLINE_CODE').AIRLINE.to_dict())
        months.append(valid.groupby('PERIOD').agg(delay_sum=('ARR_DELAY', 'sum'),
                                                  eligible_flights=('ARR_DELAY', 'size')))
        airlines.append(valid.groupby('AIRLINE_CODE').agg(delayed_flights=('DELAYED', 'sum'),
                                                          eligible_flights=('DELAYED', 'size')))
        airports.append(chunk.groupby('ORIGIN').agg(cancelled_flights=('CANCELLED', 'sum'),
                                                    sample_flights=('CANCELLED', 'size')))
        histogram += np.histogram(valid.ARR_DELAY, bins=BINS)[0]
        outside_hist += int((valid.ARR_DELAY.lt(BINS[0]) | valid.ARR_DELAY.gt(BINS[-1])).sum())
        # Random priorities keep a reproducible uniform sample across ALL chunks.
        points = valid[['DISTANCE', 'ARR_DELAY']].dropna().copy()
        points['priority'] = rng.random(len(points))
        scatter = pd.concat([scatter, points.nsmallest(SCATTER_SIZE, 'priority')],
                            ignore_index=True).nsmallest(SCATTER_SIZE, 'priority')
        print(f'Processed {total:,} rows', flush=True)

    if not total or not eligible_n:
        raise ValueError('No data or no eligible arrival flights.')

    monthly = pd.concat(months).groupby(level=0).sum().sort_index()
    monthly['average_arrival_delay_min'] = monthly.delay_sum / monthly.eligible_flights
    # Running (rolling 12-month) average, weighted by flights.
    monthly['rolling_12m_avg_min'] = (monthly.delay_sum.rolling(12, min_periods=12).sum()
                                      / monthly.eligible_flights.rolling(12, min_periods=12).sum())
    airline = pd.concat(airlines).groupby(level=0).sum()
    airline['arrival_delay_rate_pct'] = airline.delayed_flights / airline.eligible_flights * 100
    airline['airline_name'] = airline.index.map(names)
    airport = pd.concat(airports).groupby(level=0).sum()
    airport['cancellation_rate_pct'] = airport.cancelled_flights / airport.sample_flights * 100

    kpis = {
        'sample_flights': total,
        'cancelled_flights': cancelled,
        'cancellation_rate_pct': cancelled / total * 100,
        'eligible_arrivals': eligible_n,
        'arrival_delay_rate_pct': delayed_n / eligible_n * 100,
        'mean_arrival_delay_min': delay_sum / eligible_n,
    }
    return dict(monthly=monthly, airline=airline, airport=airport, scatter=scatter.drop(columns='priority'),
                histogram=histogram, outside_hist=outside_hist, kpis=kpis, start=start, end=end)


def finish(fig, note):
    """Footer with the scope and limits of each chart."""
    fig.text(.02, .02, note, fontsize=8, color=GRAY)
    fig.tight_layout(rect=[0, .07, 1, 1])
    return fig


# ---------------------------------------------------------------------------
# Visualization 1 | Line chart
# ---------------------------------------------------------------------------
def monthly_delay_trend(d, period_note):
    m = d['monthly']
    x = pd.to_datetime(m.index)
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.plot(x, m.average_arrival_delay_min, color=BLUE, linewidth=1.6, label='Monthly mean')
    ax.plot(x, m.rolling_12m_avg_min, color=ORANGE, linewidth=2.4, label='12-month running average')
    ax.axhline(0, color='gray', linewidth=.8)
    ax.set(title='Monthly Mean Arrival Delay', xlabel='Year and month', ylabel='Mean arrival delay (minutes)')
    ax.legend(frameon=False)
    ax.grid(axis='y', alpha=.25)
    return finish(fig, 'Eligible arrivals; early arrivals included. ' + period_note)


# ---------------------------------------------------------------------------
# Visualization 2 | Horizontal bar chart
# ---------------------------------------------------------------------------
def airline_delay_rate(d, period_note):
    view = d['airline'].sort_values('arrival_delay_rate_pct')
    overall = d['kpis']['arrival_delay_rate_pct']
    fig, ax = plt.subplots(figsize=(11, 7))
    labels = [f'{name} ({code}), n={int(n):,}' for code, name, n
              in zip(view.index, view.airline_name, view.eligible_flights)]
    colors = [ORANGE if v > overall else BLUE for v in view.arrival_delay_rate_pct]
    bars = ax.barh(labels, view.arrival_delay_rate_pct, color=colors)
    ax.bar_label(bars, fmt='%.1f%%', padding=3, fontsize=8)
    ax.axvline(overall, color=GRAY, linestyle='--', linewidth=1)
    ax.text(overall, len(view) - .4, f' All airlines: {overall:.1f}%', color=GRAY, fontsize=9, va='bottom')
    ax.set(title='Arrival Delay Rate by Airline (orange = above the all-airline average)',
           xlabel=f'Arrivals delayed {DELAY_THRESHOLD_MIN}+ minutes (%)', ylabel='')
    return finish(fig, 'Pooled sample; routes and year coverage differ by airline. ' + period_note)


# ---------------------------------------------------------------------------
# Visualization 3 | Vertical bar chart
# ---------------------------------------------------------------------------
def airport_cancellation(d, period_note):
    view = (d['airport'][d['airport'].sample_flights >= MIN_AIRPORT_FLIGHTS]
            .nlargest(15, 'cancellation_rate_pct'))
    overall = d['kpis']['cancellation_rate_pct']
    fig, ax = plt.subplots(figsize=(11, 6))
    if view.empty:
        ax.axis('off')
        ax.text(.5, .5, f'No origin airport has {MIN_AIRPORT_FLIGHTS:,}+ flights in this input.',
                ha='center', va='center')
    else:
        bars = ax.bar(view.index, view.cancellation_rate_pct, color=ORANGE)
        ax.bar_label(bars, labels=[f'n={int(n):,}' for n in view.sample_flights], fontsize=7, padding=2)
        ax.axhline(overall, color=GRAY, linestyle='--', linewidth=1, label=f'All airports: {overall:.2f}%')
        ax.legend(frameon=False)
    ax.set(title='Top 15 Origin Airports by Cancellation Rate', xlabel='Origin airport',
           ylabel='Cancellation rate (%)')
    return finish(fig,
                  f'Airports with at least {MIN_AIRPORT_FLIGHTS:,} sample flights. ' + period_note)


# ---------------------------------------------------------------------------
# Visualization 4 | Histogram
# ---------------------------------------------------------------------------
def delay_distribution(d, period_note):
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.bar(BINS[:-1], d['histogram'], width=10, align='edge', color=BLUE, edgecolor='white')
    ax.axvline(DELAY_THRESHOLD_MIN, color=ORANGE, linewidth=1.5,
               label=f'{DELAY_THRESHOLD_MIN}-minute delay threshold')
    ax.axvline(d['kpis']['mean_arrival_delay_min'], color=GRAY, linestyle='--', linewidth=1,
               label=f"Mean: {d['kpis']['mean_arrival_delay_min']:.1f} min")
    ax.legend(frameon=False)
    ax.set(title='Arrival Delay Distribution', xlabel='Arrival delay (minutes; negative = early)',
           ylabel='Sample flight count')
    return finish(fig,
                  f"Displayed range -120 to 360 min; {d['outside_hist']:,} flights outside it (still in KPIs). "
                  + period_note)


# ---------------------------------------------------------------------------
# Visualization 5 | Scatter plot
# ---------------------------------------------------------------------------
def distance_vs_delay(d, period_note):
    s = d['scatter']
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.scatter(s.DISTANCE, s.ARR_DELAY, s=8, alpha=.18, color=BLUE)
    corr = s.DISTANCE.corr(s.ARR_DELAY) if len(s) > 2 else float('nan')
    ax.set(title=f'Flight Distance and Arrival Delay (correlation r = {corr:.2f})',
           xlabel='Distance (miles)', ylabel='Arrival delay (minutes)')
    return finish(fig,
                  f'Random sample of {len(s):,} eligible flights, seed 42. Association does not establish causation.')


# ---------------------------------------------------------------------------
# Visualization 6 | Text table
# ---------------------------------------------------------------------------
def summary_table(d, period_note):
    k = d['kpis']
    rows = [('Sample flights (total)', f"{k['sample_flights']:,}"),
            ('Cancelled flights (total)', f"{k['cancelled_flights']:,}"),
            ('Cancellation rate', f"{k['cancellation_rate_pct']:.2f}%"),
            ('Eligible arrival flights (total)', f"{k['eligible_arrivals']:,}"),
            (f'Arrival delay rate ({DELAY_THRESHOLD_MIN}+ min)', f"{k['arrival_delay_rate_pct']:.2f}%"),
            ('Mean arrival delay (average)', f"{k['mean_arrival_delay_min']:.2f} min")]
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.axis('off')
    ax.set_title('Flight Operations Summary', pad=18)
    table = ax.table(cellText=rows, colLabels=['Metric', 'Value'], cellLoc='left', loc='center', colWidths=[.65, .25])
    table.auto_set_font_size(False)
    table.set_fontsize(12)
    table.scale(1, 2)
    return finish(fig, 'Arrival KPIs exclude cancelled, diverted and missing-delay records. ' + period_note)


VISUALS = [
    ('01_monthly_delay', monthly_delay_trend),
    ('02_airline_delay_rate', airline_delay_rate),
    ('03_airport_cancellation', airport_cancellation),
    ('04_delay_histogram', delay_distribution),
    ('05_distance_delay', distance_vs_delay),
    ('06_summary_table', summary_table),
]


def cover_page(d, input_path):
    fig = plt.figure(figsize=(11, 5))
    fig.text(.06, .70, OPERATIONAL_REPORT_TITLE, fontsize=20, weight='bold', color='#1f2937')
    fig.text(.06, .58, f"Data: {Path(input_path).name}  |  {d['start']:%B %d, %Y} to {d['end']:%B %d, %Y}",
             fontsize=11, color=GRAY)
    fig.text(.06, .50, f"{d['kpis']['sample_flights']:,} sampled flights  |  Generated {datetime.now():%Y-%m-%d %H:%M}",
             fontsize=11, color=GRAY)
    fig.text(.06, .30, 'Group project, George Brown Polytechnic', fontsize=11, color='#1f2937')
    return fig


def main():
    parser = argparse.ArgumentParser(description='Operational dashboard')
    parser.add_argument('--input', type=Path, default=None,
                        help='Cleaned CSV or normalized .xlsx workbook (default: newest cleaned file)')
    args = parser.parse_args()
    args.input = args.input or default_input(Path(__file__).resolve().parent)
    print('Input:', args.input)
    if not args.input.is_file():
        raise FileNotFoundError(f'Input not found: {args.input}')

    out = Path(__file__).resolve().parent / ('dashboard_' + datetime.now().strftime('%Y%m%d_%H%M%S'))
    out.mkdir()
    d = aggregate(args.input)

    for name, table in [('monthly_kpis', d['monthly']), ('airline_kpis', d['airline']),
                        ('airport_kpis', d['airport'])]:
        table.to_csv(out / f'{name}.csv')
    pd.Series(d['kpis'], name='value').rename_axis('metric').to_csv(out / 'overall_kpis.csv')
    d['scatter'].to_csv(out / 'scatter_sample.csv', index=False)

    plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False})
    period_note = f"Sample period: {d['start']:%Y-%m-%d} to {d['end']:%Y-%m-%d}"
    with PdfPages(out / 'operational_dashboard.pdf') as pdf:
        cover = cover_page(d, args.input)
        pdf.savefig(cover)
        plt.close(cover)
        for filename, draw in VISUALS:
            fig = draw(d, period_note)
            fig.savefig(out / f'{filename}.png', dpi=200)
            pdf.savefig(fig)
            plt.close(fig)
    print('Saved six PNG charts, operational_dashboard.pdf and supporting CSVs to:', out)


if __name__ == '__main__':
    main()
