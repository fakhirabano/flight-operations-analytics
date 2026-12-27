"""Interactive executive scorecard: four KPIs, period comparisons and what-if targets.

Structure adapted from the course instructor's Dash examples.
Install: python -m pip install -r requirements.txt
Run:     python executive_scorecard.py      (uses the newest cleaned file automatically)
   or:   python executive_scorecard.py --input "C:/path/flights_cleaned.csv"
Then open http://127.0.0.1:8050. Ctrl+C stops the server.
Only aggregated data is sent to the browser. Chunked reading supports large files.
"""
# ================= INPUT CSV FILE (EDIT HERE) =================
INPUT_CSV = None  # Example: r"C:\data\flights_cleaned.csv"
# =============================================================
from pathlib import Path
import argparse
import math
import pandas as pd
from dash import Dash, dcc, html, Input, Output
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from common import (EXECUTIVE_REPORT_TITLE, DELAY_THRESHOLD_MIN, arrival_eligible,
                           iter_flight_chunks, validate_chunk, comparable_months, default_input)

TITLE = EXECUTIVE_REPORT_TITLE  # edit it in common.py
BASELINE_YEAR = 2023
ARRIVAL_TARGET = 20.0
CANCEL_TARGET = 1.50
DEADLINE = 'August 31, 2024'
CHUNK_SIZE = 100_000
GREEN, RED, GRAY = '#16805b', '#b42318', '#64748b'
BOX = {'background':'white','border':'1px solid #dce4ec','borderRadius':'12px','padding':'20px','flex':'1','minWidth':'190px'}

def select_input(cli_path=None):
    selected = cli_path or INPUT_CSV
    if not selected:
        auto=default_input(Path(__file__).resolve().parent)
        if auto.is_file(): selected=auto
    if not selected:
        try:
            import tkinter as tk
            from tkinter import filedialog
            root=tk.Tk(); root.withdraw()
            selected=filedialog.askopenfilename(title='Select the cleaned CSV or normalized workbook',filetypes=[('Cleaned CSV or normalized workbook','*.csv *.xlsx')])
            root.destroy()
        except Exception:
            selected=None
        if not selected: selected=input('Path to flights_cleaned.csv: ').strip().strip('"')
    path=Path(selected).expanduser()
    if not path.is_file(): raise FileNotFoundError(f'CSV not found: {path}')
    return path

COUNT_COLS=['flights','cancelled','eligible','delayed','delay_sum']

def load_monthly(path):
    """Single pass over the CSV. Uses the shared eligibility and validation rules, kept
    at year-month grain so the annual and quarterly views share one read.
    Weighted aggregates (counts and sums), never means of rates."""
    frames=[]; total=0
    cols=['FL_DATE','CANCELLED','DIVERTED','ARR_DELAY']
    for chunk in iter_flight_chunks(path,cols,CHUNK_SIZE):
        total+=len(chunk)
        d=validate_chunk(chunk)  # shared validation (common.py)
        chunk=chunk.assign(ARR_DELAY=pd.to_numeric(chunk.ARR_DELAY,errors='coerce'))
        delay=chunk.ARR_DELAY
        if delay.dropna().isin([float('inf'),-float('inf')]).any():
            raise ValueError('ARR_DELAY has invalid numeric values.')
        eligible=arrival_eligible(chunk)
        t=pd.DataFrame({'year':d.dt.year,'month':d.dt.month,'flights':1,'cancelled':chunk.CANCELLED.eq(1).astype(int),'eligible':eligible.astype(int),'delayed':(eligible & delay.ge(DELAY_THRESHOLD_MIN)).astype(int),'delay_sum':delay.where(eligible,0)})
        frames.append(t.groupby(['year','month'])[COUNT_COLS].sum())
        print(f'Loaded {total:,} records',flush=True)
    if not frames: raise ValueError('Empty input.')
    return pd.concat(frames).groupby(level=[0,1]).sum().sort_index(),total

def add_rates(t):
    """KPI 1-3 from summed counts."""
    t=t.copy()
    for name,num,den,scale in [('arrival_rate','delayed','eligible',100),('cancel_rate','cancelled','flights',100),('mean_delay','delay_sum','eligible',1)]:
        t[name]=t[num]/t[den].replace(0,float('nan'))*scale
    return t

def annual_jan_aug(monthly):
    """Annual table: Jan-Aug only, so every year is compared like-for-like with 2023."""
    last_year=monthly.index.get_level_values('year').max()
    last_month=monthly.loc[last_year].index.max()
    if last_month!=8:
        print(f'WARNING: data ends in month {last_month}, not August; labels saying "Jan-Aug" need updating.')
    a=add_rates(monthly[monthly.index.get_level_values('month')<=last_month].groupby(level='year').sum().sort_index())
    a['yoy_improvement']=[a.loc[y-1,'arrival_rate']-a.loc[y,'arrival_rate'] if y-1 in a.index else float('nan') for y in a.index]
    if BASELINE_YEAR not in a.index or a.loc[BASELINE_YEAR,'eligible']==0:
        raise ValueError('Targets require eligible Jan-Aug 2023 data.')
    return a

def load_baselines(path):
    """Kept for compatibility with earlier parts: returns the Jan-Aug annual table and row count."""
    monthly,total=load_monthly(path)
    return annual_jan_aug(monthly),total

def scenario(baseline_rate,reduction_pct,target=ARRIVAL_TARGET):
    if not 0<=reduction_pct<=100: raise ValueError('Improvement must be 0-100%.')
    rate=float(baseline_rate)*(1-reduction_pct/100)
    required=max(0,(1-target/baseline_rate)*100) if baseline_rate>0 else 0
    return rate,required,rate<=target+1e-10

def card(title,value,note,color=GRAY):
    return html.Div([html.Div(title,style={'fontSize':'14px','color':GRAY}),html.Div(value,style={'fontSize':'30px','fontWeight':'700','color':color,'margin':'8px 0'}),html.Div(note,style={'fontSize':'13px','color':GRAY})],style=BOX)

# =====================================================================================
# PERIOD-OVER-PERIOD COMPARISONS WITH COLOUR-CODED TREND INDICATORS
# Visuals: KPI comparison cards, KPI trend small
# multiples, and the period comparison matrix in the "Period-over-period comparisons" section.
# =====================================================================================
MIN_ELIGIBLE = 500                  # volume guard: never compare periods with fewer eligible arrivals
GREEN_BG, RED_BG = '#e7f4ee', '#fbeceb'
KPI_SPECS = [
    # key, title, Balanced Scorecard pillar, display unit, change unit, higher is better?, show relative %?
    ('arrival_rate','Arrival Delay Rate','Customer','%','pp',False,True),
    ('cancel_rate','Cancellation Rate','Internal Business Processes','%','pp',False,True),
    ('mean_delay','Average Arrival Delay','Operational Efficiency',' min','min',False,False),  # can cross zero: no relative %
    ('yoy_improvement','YoY Improvement in Arrival Delay Rate','Learning & Growth',' pp','pp',True,False),
]
COMPARISON_MODES = {
    'yoy':   'Year over year (Jan-Aug vs prior Jan-Aug)',
    'qoq':   'Quarter over previous quarter',
    'q_yoy': 'Quarter vs same quarter last year',
}
STATUS_STYLE = {  # colour = good/bad for the business; the arrow shows which way the number moved
    'better':      (GREEN, 'Improved'),
    'worse':       (RED,   'Worsened'),
    'flat':        (GRAY,  'No change'),
    'no_baseline': (GRAY,  'No prior baseline'),
    'no_value':    (GRAY,  'Not available'),
    'low_volume':  (GRAY,  'Too few records to compare'),
}

def quarterly_table(monthly):
    """Complete calendar quarters only. A partial quarter (e.g. Q3 2023 = Jul-Aug) is dropped
    rather than compared against a full quarter."""
    m=monthly.reset_index()
    m['quarter']=(m.month-1)//3+1
    months_present=m.groupby(['year','quarter']).month.nunique()
    q=add_rates(m.groupby(['year','quarter'])[COUNT_COLS].sum())
    q['complete']=months_present.eq(3)
    partial=[f'{y} Q{n}' for (y,n) in q.index[~q.complete]]
    q=q[q.complete].drop(columns='complete')
    # KPI 4 at quarterly grain: same quarter last year's arrival delay rate minus this quarter's.
    q['yoy_improvement']=[q.loc[(y-1,n),'arrival_rate']-q.loc[(y,n),'arrival_rate'] if (y-1,n) in q.index else float('nan') for (y,n) in q.index]
    return q,partial

def _status(cur,prior,cur_n,prior_n,higher_is_better):
    if math.isnan(cur): return 'no_value'
    if prior is None or math.isnan(prior): return 'no_baseline'
    if cur_n<MIN_ELIGIBLE or prior_n<MIN_ELIGIBLE: return 'low_volume'
    diff=round(cur-prior,2)
    if diff==0: return 'flat'
    return 'better' if (diff>0)==higher_is_better else 'worse'

def build_comparisons(annual,quarterly,mode):
    """One row per period and KPI: current value, prior value, change, relative change, status."""
    if mode=='yoy':
        table=annual; labels={y:f'{y} (Jan-Aug)' for y in table.index}
        prior_of=lambda p:p-1
    else:
        table=quarterly; labels={p:f'{p[0]} Q{p[1]}' for p in table.index}
        prior_of=(lambda p:(p[0]-1,4) if p[1]==1 else (p[0],p[1]-1)) if mode=='qoq' else (lambda p:(p[0]-1,p[1]))
    rows=[]
    for p in table.index:
        pp=prior_of(p); has_prior=pp in table.index
        for key,title,pillar,unit,dunit,up,rel in KPI_SPECS:
            cur=float(table.loc[p,key]); prior=float(table.loc[pp,key]) if has_prior else None
            st=_status(cur,prior,table.loc[p,'eligible'],table.loc[pp,'eligible'] if has_prior else 0,up)
            diff=cur-prior if st in ('better','worse','flat') else float('nan')
            pct=diff/abs(prior)*100 if rel and st in ('better','worse','flat') and prior>0 else float('nan')
            rows.append({'period':p,'label':labels[p],'prior_label':labels[pp] if has_prior else None,'kpi':key,
                         'value':cur,'prior':prior,'diff':diff,'pct':pct,'status':st,
                         'flights':int(table.loc[p,'flights']),'eligible':int(table.loc[p,'eligible'])})
    return pd.DataFrame(rows,columns=['period','label','prior_label','kpi','value','prior','diff','pct','status','flights','eligible'])

def _fmt(v,unit):
    return '-' if v is None or (isinstance(v,float) and math.isnan(v)) else f'{v:.2f}{unit}'

def _arrow(diff):
    return '▲' if diff>0 else '▼' if diff<0 else '▶'

def comparison_card(r,spec):
    key,title,pillar,unit,dunit,up,rel=spec
    color,word=STATUS_STYLE[r.status]
    if r.status in ('better','worse','flat'):
        change=f"{_arrow(round(r['diff'],2))} {r['diff']:+.2f} {dunit}"+('' if math.isnan(r.pct) else f' ({r.pct:+.1f}%)')
        detail=f"{word} vs {r.prior_label}: {_fmt(r.prior,unit)}"
    elif r.status=='no_value':
        change='No prior year in dataset'; detail='KPI needs the previous year to exist'
    else:
        change=word; detail='No comparable earlier period in the dataset' if r.status=='no_baseline' else f'Minimum {MIN_ELIGIBLE:,} eligible arrivals per period'
    goal='Higher is better' if up else 'Lower is better'
    return html.Div([
        html.Div(pillar.upper(),style={'fontSize':'11px','letterSpacing':'0.06em','color':GRAY}),
        html.Div(title,style={'fontSize':'14px','fontWeight':600,'color':'#1f2937','marginTop':'2px'}),
        html.Div(_fmt(r.value,unit) if r.status!='no_value' else 'n/a',style={'fontSize':'30px','fontWeight':'700','color':'#1f2937','margin':'8px 0 4px'}),
        html.Div(change,style={'fontSize':'16px','fontWeight':700,'color':color}),
        html.Div(detail,style={'fontSize':'13px','color':GRAY,'marginTop':'4px'}),
        html.Div(goal,style={'fontSize':'12px','color':GRAY,'marginTop':'8px'}),
    ],style={**BOX,'borderTop':f'5px solid {color}'})

def trend_figure(comp,selected):
    """Small multiples, one per KPI. Marker colour = status vs that period's comparison period."""
    fig=make_subplots(rows=2,cols=2,subplot_titles=[s[1] for s in KPI_SPECS],vertical_spacing=0.2,horizontal_spacing=0.09)
    for i,spec in enumerate(KPI_SPECS):
        key,title,pillar,unit,dunit,up,rel=spec
        k=comp[comp.kpi.eq(key)&comp.status.ne('no_value')]
        colors=[STATUS_STYLE[s][0] for s in k.status]
        sizes=[15 if p==selected else 9 for p in k.period]
        hover=[f"{l}<br>{title}: {_fmt(v,unit)}<br>"+(f"{_arrow(round(d,2))} {d:+.2f} {dunit} vs {pl} ({STATUS_STYLE[s][1].lower()})" if s in ('better','worse','flat') else STATUS_STYLE[s][1])
               for l,v,d,pl,s in zip(k['label'],k['value'],k['diff'],k['prior_label'],k['status'])]
        row,col=i//2+1,i%2+1
        fig.add_trace(go.Scatter(x=list(k.label),y=list(k.value),mode='lines+markers',line=dict(color='#cbd5e1',width=2),
                                 marker=dict(color=colors,size=sizes,line=dict(color='white',width=1.5)),
                                 hovertext=hover,hoverinfo='text',showlegend=False),row=row,col=col)
        if key=='yoy_improvement': fig.add_hline(y=0,line_color='#94a3b8',line_width=1,row=row,col=col)
        fig.update_yaxes(title_text=dunit if dunit!='pp' else ('pp' if key=='yoy_improvement' else '%'),row=row,col=col,gridcolor='#eef2f6')
        fig.update_xaxes(tickangle=-45 if len(k)>6 else 0,row=row,col=col,showgrid=False)
    fig.update_layout(template='plotly_white',height=620,margin=dict(t=60,b=40,l=50,r=20),
                      title='KPI trends | marker colour: green improved, red worsened, gray no change / no baseline')
    return fig

def comparison_matrix(comp,selected):
    """Conditional-colour table: every KPI x every period, with arrow and change vs comparison period."""
    periods=list(dict.fromkeys(comp.period)); labels=dict(zip(comp.period,comp.label))
    cell={'padding':'8px 10px','borderBottom':'1px solid #e5e7eb','textAlign':'center','fontSize':'13px','whiteSpace':'nowrap'}
    head=html.Tr([html.Th('KPI',style={**cell,'textAlign':'left'})]+[html.Th(labels[p].replace(' (Jan-Aug)',''),style={**cell,'fontWeight':700,'background':'#eef4f8' if p==selected else 'white'}) for p in periods])
    body=[]
    for key,title,pillar,unit,dunit,up,rel in KPI_SPECS:
        tds=[html.Td(title,style={**cell,'textAlign':'left','fontWeight':600})]
        for p in periods:
            r=comp[(comp.kpi==key)&(comp.period==p)].iloc[0]
            color,word=STATUS_STYLE[r.status]
            bg=GREEN_BG if r.status=='better' else RED_BG if r.status=='worse' else 'white'
            sub=f"{_arrow(round(r['diff'],2))} {r['diff']:+.2f}" if r.status in ('better','worse','flat') else ('n/a' if r.status=='no_value' else 'no prior baseline')
            tds.append(html.Td([html.Div(_fmt(r.value,unit) if r.status!='no_value' else '-'),html.Div(sub,style={'color':color,'fontWeight':700,'fontSize':'12px'})],
                               style={**cell,'background':bg,'outline':'2px solid #216682' if p==selected else 'none'}))
        body.append(html.Tr(tds))
    return html.Div(html.Table([html.Thead(head),html.Tbody(body)],style={'borderCollapse':'collapse','width':'100%'}),style={'overflowX':'auto'})

def data_facts(quarterly):
    """Numbers quoted in the notes are computed from the input, not typed in."""
    facts={'min_q':int(quarterly.flights.min()) if len(quarterly) else 0,'covid':None}
    if (2019,2) in quarterly.index and (2020,2) in quarterly.index:
        facts['covid']=(1-quarterly.loc[(2020,2),'flights']/quarterly.loc[(2019,2),'flights'])*100
    return facts

def period_comparison_section(facts=None):
    """Layout block for period comparisons. Inserted into the scorecard by make_app()."""
    facts=facts or {'min_q':0,'covid':None}
    covid=(f"2020 reflects the COVID-19 drop in flying (Q2 2020 has {facts['covid']:.0f}% fewer sampled flights than Q2 2019). "
           'Comparisons into and out of 2020 are real but not typical.') if facts['covid'] is not None else \
          '2020 reflects the COVID-19 drop in flying. Comparisons into and out of 2020 are real but not typical.'
    return html.Div([
        html.H2('Period-over-period comparisons'),
        html.P('Each KPI is compared with its comparison period. The arrow shows which way the number moved; the colour shows whether that move is good (green) or bad (red) for the business. Gray means no change, or no valid prior baseline.'),
        html.Div([
            html.Div([html.Label('Comparison',style={'fontWeight':700}),
                      dcc.RadioItems(id='pop-mode',options=[{'label':v,'value':k} for k,v in COMPARISON_MODES.items()],value='yoy',
                                     labelStyle={'display':'block','margin':'4px 0'})],style={'flex':'2','minWidth':'260px'}),
            html.Div([html.Label('Current period',style={'fontWeight':700}),dcc.Dropdown(id='pop-period',clearable=False)],style={'flex':'1','minWidth':'200px'}),
        ],style={**BOX,'display':'flex','gap':'24px','flexWrap':'wrap'}),
        html.Div(id='pop-caption',style={'margin':'14px 0 4px','color':GRAY,'fontSize':'13px'}),
        html.Div(id='pop-cards',style={'display':'flex','gap':'12px','flexWrap':'wrap','marginTop':'8px'}),
        html.Div(dcc.Graph(id='pop-trend'),style={**BOX,'marginTop':'16px','padding':'8px'}),
        html.H3('Comparison matrix'),
        html.Div(id='pop-matrix',style={**BOX,'padding':'8px'}),
        html.Details([html.Summary('How these comparisons are made'),html.Ul([
            html.Li('Year over year is the default. Every year uses January-August only, because the dataset ends on August 31, 2023; comparing a full year with eight months would be misleading.'),
            html.Li(f"Quarterly views are offered because the data is dense enough: the smallest complete quarter has {facts['min_q']:,} sampled flights."),
            html.Li(id='pop-partial-note'),
            html.Li('Quarter over previous quarter mixes seasons (for example, summer peaks versus spring). Use "same quarter last year" to remove seasonality.'),
            html.Li('KPI 4 (YoY Improvement) needs two years of data, so 2019 has no value and 2020 has no prior baseline. At quarterly grain it is the same quarter last year minus this quarter.'),
            html.Li('Changes are absolute: percentage points (pp) for rates, minutes for average delay. Relative change (%) is shown in brackets for the two rate KPIs only, because average delay and KPI 4 can cross zero.'),
            html.Li(covid),
            html.Li('Cancellation code D ("Security") is used for most 2020 cancellations in this source, almost certainly pandemic cancellations. Do not read 2020 code-D cancellations as security events.'),
            html.Li(f'Volume guard: a comparison is withheld if either period has fewer than {MIN_ELIGIBLE:,} eligible arrivals.'),
        ])])
    ])

def make_app(a,total,path,quarterly=None,partial_quarters=()):
    app=Dash(__name__);app.title='Maple Sky | KPI What-if'
    if quarterly is None: quarterly=a.iloc[0:0]  # annual-only fallback
    comparisons={m:build_comparisons(a,quarterly,m) for m in COMPARISON_MODES}  # precomputed (small)
    b=a.loc[BASELINE_YEAR]; baseline=float(b.arrival_rate)
    app.layout=html.Div(style={'fontFamily':'Segoe UI,Arial,sans-serif','background':'#f4f7fb','minHeight':'100vh','padding':'28px'},children=[
        html.Div(style={'maxWidth':'1250px','margin':'auto'},children=[
            html.Div('MAPLE SKY ANALYTICS',style={'color':'#216682','fontWeight':700}),html.H1(TITLE,style={'fontSize':'28px'}),
            html.P(f'Interactive KPI scenario'),
            html.P(f'Input: {path.name} | {total:,} flight records | Comparisons: January-August only. Actual data and scenario outputs are separated.'),
            html.H2('Observed performance'),
            html.Label('Reporting year'),dcc.Dropdown(id='year',options=[{'label':str(y),'value':int(y)} for y in a.index],value=2023,clearable=False,style={'maxWidth':'240px'}),
            html.Div(id='actual-cards',style={'display':'flex','gap':'12px','flexWrap':'wrap','marginTop':'18px'}),
            html.P('Rates and mean delay: lower is better. YoY improvement: higher is better. pp = percentage points.'),
            period_comparison_section(data_facts(quarterly)),
            html.H2('What if fewer flights arrived late?'),
            html.P('Fixed planning baseline: Jan-Aug 2023. Assume a share of flights that arrived at least 15 minutes late instead arrives less than 15 minutes late. The eligible-flight denominator stays fixed.'),
            html.Div([html.Label('Assumed reduction in delayed flights (%)',style={'fontWeight':700}),dcc.Slider(id='improvement',min=0,max=40,step=0.1,value=0,marks={i:f'{i}%' for i in range(0,41,5)},tooltip={'placement':'bottom','always_visible':True}),html.Div(id='scenario-cards',style={'display':'flex','gap':'12px','flexWrap':'wrap','marginTop':'28px'}),html.Div(id='scenario-text',style={'marginTop':'18px'}),dcc.Graph(id='scenario-chart')],style={**BOX,'padding':'28px'}),
            html.H2('What if fewer flights were cancelled?'),
            html.P('Independent scenario | Fixed baseline: Jan-Aug 2023. Assume a share of previously cancelled flights avoids cancellation. Total sampled flights stay fixed.'),
            html.Div([
                html.Label('Assumed reduction in cancelled flights (%)',style={'fontWeight':700}),
                dcc.Slider(id='cancellation-improvement',min=0,max=40,step=0.1,value=0,marks={i:f'{i}%' for i in range(0,41,5)},tooltip={'placement':'bottom','always_visible':True}),
                html.Div(id='cancellation-cards',style={'display':'flex','gap':'12px','flexWrap':'wrap','marginTop':'28px'}),
                html.Div(id='cancellation-text',style={'marginTop':'18px'}),
                dcc.Graph(id='cancellation-chart'),
                html.P('Independent sensitivity analysis: avoided cancellations are not automatically counted as on-time arrivals. Their arrival outcomes are unknown, so this scenario does not update the arrival-delay denominator or the delay simulation.')
            ],style={**BOX,'padding':'28px'}),
            html.H3('Assumptions'),
            html.P(f'This control changes the defined Arrival Delay Rate KPI. Target: <= {ARRIVAL_TARGET:.2f}% for Jan-Aug 2024, by {DEADLINE}. The separate cancellation control changes Cancellation Rate against its <= {CANCEL_TARGET:.2f}% target.'),
            html.P('This is a historical planning scenario, not observed 2024 performance or a forecast. The arrival-delay scenario assumes no changes to cancellations, diversions, total eligible arrivals or service mix. The cancellation scenario holds total sampled flights fixed. These are independent scenarios, not a joint flight-outcome model. The slider does not specify delay minutes, so it does not recalculate mean arrival delay. It assumes an outcome, not a proven intervention effect.'),
            html.Details([html.Summary('KPI definitions and integration notes'),html.P('Arrival delay rate = eligible flights with ARR_DELAY >=15 / eligible arrivals x100. Eligible = CANCELLED=0, DIVERTED=0 and known ARR_DELAY. Cancellation rate = CANCELLED=1 / validated-status flights x100. Mean arrival delay includes negative values. YoY improvement = prior-year arrival delay rate minus current-year rate.'),html.P('The reporting-year selector controls observed cards only. Both what-if baselines stay fixed at 2023. A scenario improvement versus 2023 is not an observed YoY change.'),html.P('Input is not uploaded to an external service by this app. Baselines are calculated from the selected file.')])
        ])])

    @app.callback(Output('actual-cards','children'),Input('year','value'))
    def render_actual(year):
        r=a.loc[year]; prior=year-1
        result=[]
        for key,title,unit,up in [('arrival_rate','Arrival Delay Rate','%',False),('cancel_rate','Cancellation Rate','%',False),('mean_delay','Average Arrival Delay',' min',False),('yoy_improvement','YoY Improvement in Arrival Delay Rate',' pp',True)]:
            v=float(r[key]);pv=float(a.loc[prior,key]) if prior in a.index else float('nan')
            if math.isnan(v):result.append(card(title,'No prior baseline','Consecutive-year data unavailable'));continue
            if math.isnan(pv):note='No prior baseline for period comparison';color=GRAY
            else:
                diff=v-pv;good=diff>0 if up else diff<0;color=GRAY if abs(diff)<1e-10 else GREEN if good else RED
                arrow='UP' if diff>0 else 'DOWN' if diff<0 else 'FLAT'
                note=f'{arrow} {diff:+.2f} '+('min' if key=='mean_delay' else 'pp')+f' versus {prior}'
            result.append(card(title,f'{v:.2f}{unit}',note,color))
        return result

    @app.callback(Output('scenario-cards','children'),Output('scenario-text','children'),Output('scenario-chart','figure'),Input('improvement','value'))
    def render_what_if(reduction):
        value,required,met=scenario(baseline,reduction)
        color=GREEN if met else RED
        cards=[card('Actual baseline | Jan-Aug 2023',f'{baseline:.2f}%','Arrival Delay Rate'),card('Simulated Arrival Delay Rate',f'{value:.2f}%',f'{value-baseline:+.2f} pp versus baseline',color),card('Proposed target',f'<= {ARRIVAL_TARGET:.2f}%','Jan-Aug 2024 | '+DEADLINE)]
        text=html.Div([html.Strong('TARGET MET IN SCENARIO' if met else 'TARGET NOT MET IN SCENARIO',style={'color':color}),html.P(f'Assumed relative reduction: {reduction:.1f}%. Minimum required: {required:.2f}% of delayed flights. Baseline eligible arrivals: {int(b.eligible):,}; delayed arrivals: {int(b.delayed):,}.'),html.P(f'Formula: {baseline:.4f}% x (1 - {reduction:.1f}/100) = {value:.4f}%. This is a relative reduction, not subtraction of {reduction:.1f} percentage points.')])
        fig=go.Figure(go.Bar(x=['Actual baseline (2023)','Simulated scenario'],y=[baseline,value],marker_color=['#54748b',color],text=[f'{baseline:.2f}%',f'{value:.2f}%'],textposition='outside'))
        fig.add_hline(y=ARRIVAL_TARGET,line_dash='dash',line_color='#216682',annotation_text='20% target');fig.update_layout(template='plotly_white',title='Defined KPI: Arrival Delay Rate',yaxis_title='Eligible arrivals delayed >=15 min (%)',yaxis_range=[0,max(baseline,ARRIVAL_TARGET)*1.25],height=360,margin=dict(t=60,b=35))
        return cards,text,fig
    @app.callback(
        Output('cancellation-cards','children'),
        Output('cancellation-text','children'),
        Output('cancellation-chart','figure'),
        Input('cancellation-improvement','value')
    )
    def render_cancellation(reduction):
        baseline_cancel=float(b.cancel_rate)
        value,required,met=scenario(baseline_cancel,reduction,CANCEL_TARGET)
        color=GREEN if met else RED
        cards=[
            card('Actual baseline | Jan-Aug 2023',f'{baseline_cancel:.2f}%','Cancellation Rate'),
            card('Simulated Cancellation Rate',f'{value:.2f}%',f'{value-baseline_cancel:+.2f} pp versus baseline',color),
            card('Proposed target',f'<= {CANCEL_TARGET:.2f}%','Jan-Aug 2024 | '+DEADLINE)
        ]
        text=html.Div([
            html.Strong('TARGET MET IN SCENARIO' if met else 'TARGET NOT MET IN SCENARIO',style={'color':color}),
            html.P(f'Assumed relative reduction: {reduction:.1f}%. Minimum required: {required:.2f}% of cancelled flights. Baseline sampled flights: {int(b.flights):,}; cancellations: {int(b.cancelled):,}.'),
            html.P(f'Formula: {baseline_cancel:.4f}% x (1 - {reduction:.1f}/100) = {value:.4f}%. This is a relative reduction in cancellations, not subtraction of percentage points.'),
            html.P('The cancellation slider affects this block only. Observed KPI cards and the arrival-delay simulation remain based on their own inputs.')
        ])
        fig=go.Figure(go.Bar(x=['Actual baseline (2023)','Simulated scenario'],y=[baseline_cancel,value],marker_color=['#54748b',color],text=[f'{baseline_cancel:.2f}%',f'{value:.2f}%'],textposition='outside'))
        fig.add_hline(y=CANCEL_TARGET,line_dash='dash',line_color='#216682',annotation_text='1.50% target')
        fig.update_layout(template='plotly_white',title='Defined KPI: Cancellation Rate',yaxis_title='Cancelled sampled flights (%)',yaxis_range=[0,max(baseline_cancel,CANCEL_TARGET)*1.25],height=360,margin=dict(t=60,b=35))
        return cards,text,fig

    # ---------------- Period-over-period callbacks ----------------
    @app.callback(Output('pop-period','options'),Output('pop-period','value'),Output('pop-partial-note','children'),Input('pop-mode','value'))
    def update_period_options(mode):
        comp=comparisons[mode]
        periods=comp.drop_duplicates('period')
        options=[{'label':l,'value':str(p)} for p,l in zip(periods.period,periods.label)]
        comparable=comp[comp.kpi.eq('arrival_rate')&comp.status.isin(['better','worse','flat'])]
        default=str(comparable.period.iloc[-1]) if len(comparable) else (options[-1]['value'] if options else None)
        note=('Partial quarters are left out of quarterly views so a partial quarter is never compared with a full one: '+', '.join(partial_quarters)+'.') if partial_quarters else 'All quarters in the data are complete.'
        return options,default,note

    @app.callback(Output('pop-cards','children'),Output('pop-trend','figure'),Output('pop-matrix','children'),Output('pop-caption','children'),
                  Input('pop-mode','value'),Input('pop-period','value'))
    def render_period_comparison(mode,period):
        comp=comparisons[mode]
        if comp.empty or period is None:
            return [card('Period comparison','No data','No periods available for this view')],go.Figure(),html.Div(),''
        lookup={str(p):p for p in comp.period}
        selected=lookup.get(str(period),comp.period.iloc[-1])
        rows=comp[comp.period==selected].set_index('kpi')
        cards=[comparison_card(rows.loc[spec[0]],spec) for spec in KPI_SPECS]
        r=rows.iloc[0]
        caption=f"{COMPARISON_MODES[mode]} | Current: {r.label} ({r.flights:,} sampled flights, {r.eligible:,} eligible arrivals) | "+(f"Compared with: {r.prior_label}" if r.prior_label else 'No prior period in the dataset')
        return cards,trend_figure(comp,selected),comparison_matrix(comp,selected),caption

    # Exposed for small integration tests; Dash registers these callbacks above.
    app.render_actual=render_actual;app.render_what_if=render_what_if;app.render_cancellation=render_cancellation
    app.update_period_options=update_period_options;app.render_period_comparison=render_period_comparison
    return app

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Executive scorecard');parser.add_argument('--input',type=str);parser.add_argument('--port',type=int,default=8050);args=parser.parse_args()
    input_path=select_input(args.input)
    print('Input:',input_path)
    monthly,row_count=load_monthly(input_path)          # one read of the CSV for every view
    annual=annual_jan_aug(monthly)                       # annual KPIs and targets
    quarterly,partial_quarters=quarterly_table(monthly)  # quarterly views
    print('Open http://127.0.0.1:'+str(args.port)+' in your browser. Ctrl+C stops the app.')
    make_app(annual,row_count,input_path,quarterly,partial_quarters).run(host='127.0.0.1',port=args.port,debug=False)
