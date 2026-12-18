"""Rules review, 18 Dec 2026: market filters and risk levels across 2016-21, 2022-25 and 2026.

Run from the repo root after caching bars (data/bars):  python scripts/research/rules_review.py
"""
import sys, copy, json
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2]))
import pandas as pd, numpy as np
from pathlib import Path
from agent.config import load_config, Config
from agent.data import load_cached_bars
from agent import indicators as ind
from agent.backtest import run_backtest

bars = load_cached_bars(Path(__file__).resolve().parents[2] / 'data' / 'bars')
spy, vt = bars['SPY'], bars['VT']
stocks = {s: d for s, d in bars.items() if s not in ('SPY', 'VT')}
base = load_config(Path(__file__).resolve().parents[2] / 'config')
c = spy['close']
reg = {
 'SPY>200d (current)': None,
 'No market filter': pd.Series(True, index=c.index),
 'SPY>100d': c > ind.sma(c, 100),
 'SPY>50d': c > ind.sma(c, 50),
 'SPY 50d>200d': ind.sma(c, 50) > ind.sma(c, 200),
 'SPY within 3% of 200d': c > 0.97 * ind.sma(c, 200),
}
risk = {
 'Low (1% risk, 25% cap)': dict(t=1.0, cap=25, tot=6, n=4),
 'Current (2%, 25% cap, 4 pos)': dict(t=2.0, cap=25, tot=6, n=4),
 'Medium-high (3%, 35% cap, 9% total)': dict(t=3.0, cap=35, tot=9, n=4),
 'High (4%, 50% cap, 12% total)': dict(t=4.0, cap=50, tot=12, n=4),
}
windows = {'2016-21': ('2016-01-01', '2021-12-31'), '2022-25': ('2022-01-01', '2025-12-31'), '2026 (unseen)': ('2026-01-01', '2026-12-18')}

def mk(r):
    lim = copy.deepcopy(base.limits)
    lim['trade']['max_loss_per_trade_pct'] = r['t']; lim['portfolio']['max_position_pct'] = r['cap']
    lim['portfolio']['max_total_open_risk_pct'] = r['tot']; lim['portfolio']['max_open_positions'] = r['n']
    return Config(lim, base.settings, base.ranges)

def bench(df, a, b):
    s = df['close'].loc[a:b]; return round((s.iloc[-1]/s.iloc[0]-1)*100, 1), round(((s-s.cummax())/s.cummax()).min()*100, 1)

rows = []; alltrades = {}
def run(name, kind, cfg, rs, stock):
    for w, (a, b) in windows.items():
        res = run_backtest(stocks, spy, cfg, a, b, regime_series=rs)
        m = res.metrics(); t = res.trades
        months = (pd.Timestamp(b) - pd.Timestamp(a)).days / 30.4
        on = None
        if rs is not None: on = round(rs.loc[a:b].mean()*100)
        else:
            sm = ind.sma(c, 200); on = round((c > sm).loc[a:b].mean()*100)
        rows.append(dict(kind=kind, variant=name, window=w, ret=m['strategy']['total_return_pct'], dd=m['strategy']['max_drawdown_pct'],
            sharpe=m['strategy']['sharpe'], trades=len(t), per_month=round(len(t)/months, 1),
            win=m['trades'].get('win_rate_pct'), avgR=m['trades'].get('avg_r_multiple'), regime_on_pct=on,
            spy=bench(spy, a, b), vt=bench(vt, a, b)))
        if len(t): alltrades[(name, w)] = t['r_multiple'].tolist()
        print(rows[-1], flush=True)

for n, r in reg.items():
    stock = isinstance(r, tuple); rs = r[1] if stock else r
    run(n, 'regime', base, rs, stock)
for n, r in risk.items():
    if n.startswith('Current'): continue
    run(n, 'risk', mk(r), None, False)
json.dump(dict(rows=rows, trades={f'{k[0]}|{k[1]}': v for k, v in alltrades.items()}), open(str(Path(__file__).resolve().parents[2] / 'out' / 'rules_review.json'), 'w'), default=str)
