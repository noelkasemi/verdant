"""Money spent on WhatsApp messages, as billed by Meta.

Meta reports usage and cost per day and per message type (marketing, utility, authentication, service). server.py asks Meta; this module keeps the
answer in a small daily table (so Reports and exports keep working when Meta is slow or offline) and shapes it for the reports.
Amounts are in the account's billing currency, shown with a $ sign like everywhere else in Verdant."""
from datetime import datetime, date, timedelta

SCHEMA = """CREATE TABLE IF NOT EXISTS spend_daily(day TEXT NOT NULL,category TEXT NOT NULL,volume INTEGER DEFAULT 0,cost REAL DEFAULT 0,PRIMARY KEY(day,category));"""
ORDER = ('MARKETING', 'UTILITY', 'AUTHENTICATION', 'SERVICE')
LABEL = {'MARKETING': 'Marketing templates', 'UTILITY': 'Utility templates', 'AUTHENTICATION': 'Authentication', 'SERVICE': 'Service messages (free replies)', 'OTHER': 'Other'}


def _num(v):
    try: return float(v)
    except (TypeError, ValueError): return 0.0


def parse(response, tz):
    """Meta's pricing answer -> [(day, category, volume, cost)] with days in the given time zone."""
    out = []
    for block in ((response or {}).get('pricing_analytics') or {}).get('data', []):
        for pt in block.get('data_points', []):
            try: day = datetime.fromtimestamp(int(pt.get('start')), tz).strftime('%Y-%m-%d')
            except (TypeError, ValueError, OSError): continue
            cat = str(pt.get('pricing_category') or 'OTHER').upper()
            out.append((day, cat if cat in ORDER else 'OTHER', int(_num(pt.get('volume'))), _num(pt.get('cost'))))
    return out


def save(c, rows):
    """Store rows (days Meta has re-reported replace what was kept). Returns how many day/category cells were written."""
    merged = {}
    for day, cat, vol, cost in rows:
        e = merged.setdefault((day, cat), [0, 0.0]); e[0] += vol; e[1] += cost
    for (day, cat), (vol, cost) in merged.items():
        c.execute('INSERT OR REPLACE INTO spend_daily(day,category,volume,cost) VALUES(?,?,?,?)', (day, cat, vol, round(cost, 6)))
    return len(merged)


def period(c, d0, d1):
    """Everything spent from d0 to d1 (inclusive, 'YYYY-MM-DD')."""
    cats = {}; days = {}
    for r in c.execute('SELECT day,category,volume,cost FROM spend_daily WHERE day>=? AND day<=? ORDER BY day', (d0, d1)):
        e = cats.setdefault(r['category'], {'volume': 0, 'cost': 0.0}); e['volume'] += r['volume']; e['cost'] += r['cost']
        d = days.setdefault(r['day'], {'date': r['day'], 'cost': 0.0, 'paid': 0, 'service': 0, 'marketing': 0.0, 'utility': 0.0, 'other': 0.0})
        d['cost'] += r['cost']
        if r['category'] == 'SERVICE': d['service'] += r['volume']
        else: d['paid'] += r['volume']
        if r['category'] == 'MARKETING': d['marketing'] += r['cost']
        elif r['category'] == 'UTILITY': d['utility'] += r['cost']
        else: d['other'] += r['cost']
    total = sum(v['cost'] for v in cats.values())
    paid_vol = sum(v['volume'] for k, v in cats.items() if k != 'SERVICE'); paid_cost = sum(v['cost'] for k, v in cats.items() if k != 'SERVICE')
    rows = [{'category': k, 'label': LABEL[k], 'volume': cats[k]['volume'], 'cost': round(cats[k]['cost'], 4), 'share': (cats[k]['cost'] / total) if total else 0}
            for k in (*ORDER, 'OTHER') if k in cats]
    return {'total': round(total, 4), 'paid_volume': paid_vol, 'service_volume': cats.get('SERVICE', {}).get('volume', 0), 'avg_paid': round(paid_cost / paid_vol, 6) if paid_vol else None,
            'by_category': rows, 'days': [{**d, 'cost': round(d['cost'], 4), 'marketing': round(d['marketing'], 4), 'utility': round(d['utility'], 4), 'other': round(d['other'], 4)} for d in days.values()],
            'has_data': bool(cats)}


def status(c):
    s = dict(c.execute('SELECT key,value FROM settings').fetchall())
    return {'last_sync': s.get('spend_sync', ''), 'error': s.get('spend_error', ''), 'since': s.get('spend_since', '')}


def has_any(c):
    return c.execute('SELECT 1 FROM spend_daily LIMIT 1').fetchone() is not None


def _by_bucket(days, bucket, gran, keys):
    out = {}
    for d in days:
        k = bucket(date.fromisoformat(d['date']), gran).isoformat()
        e = out.setdefault(k, {'date': k, **{x: 0 for x in keys}})
        for x in keys: e[x] += d[x]
    return out


def overlay(rep, c, per, flt, bucket, gran):
    """Add the money to a finished report: rep['spend'] with this period, the one before, a series that lines up with rep['daily'], and an
    estimated cost on each campaign (messages delivered x the period's average price of a paid message, because Meta does not bill per campaign)."""
    st = status(c)
    cur = period(c, per['from'], per['to'])
    prev = period(c, per['prev']['from'], per['prev']['to']) if per.get('prev') else None
    g = {'on': cur['has_data'] or has_any(c), 'cur': cur, 'prev': prev, 'last_sync': st['last_sync'], 'error': st['error'], 'scope': 'all', 'note': '', 'estimate_only': False, 'series': []}
    rep['spend'] = g
    keys = ('cost', 'marketing', 'utility', 'other')
    buckets = _by_bucket(cur['days'], bucket, gran, (*keys, 'paid', 'service'))
    g['series'] = [{'date': b['date'], **{k: round(buckets.get(b['date'], {}).get(k, 0), 4) for k in keys}, 'paid': buckets.get(b['date'], {}).get('paid', 0), 'service': buckets.get(b['date'], {}).get('service', 0)} for b in rep['daily']]
    avg = cur['avg_paid']
    if avg is None and prev: avg = prev['avg_paid']
    for camp in rep['campaigns']:
        paid = bool(camp.get('template')) and camp.get('template') != 'free text'
        camp['cost'] = 0.0 if not paid else (round(camp['delivered'] * avg, 4) if avg is not None else None)      # free text inside the 24-hour window is free
    if flt.get('campaign'):
        g['scope'] = 'campaign'; g['estimate_only'] = True
        est = sum(x['cost'] or 0 for x in rep['campaigns'] if x['id'] == int(flt['campaign']))
        g['cur'] = {**cur, 'total': round(est, 4), 'by_category': [], 'days': [], 'estimated': True}
        g['prev'] = None; g['series'] = []
        g['note'] = 'Meta bills per message, not per campaign. This is an estimate: the campaign’s delivered messages at this period’s average price of a paid message.'
    elif flt.get('list'):
        g['scope'] = 'list'; g['note'] = 'Meta bills per message, not per list, so this is everything spent in the period.'
    return g
