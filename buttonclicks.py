"""Meta's own button-click numbers (WhatsApp "template analytics").

Meta counts, per template and per day, how many people tapped each button. Nothing goes through this computer, so
the links in messages go straight to the real website and keep working when the PC is off.
Meta only keeps read and click numbers for a few days after a message is sent, so Verdant saves what Meta reports
(keeping the highest number it has seen for each day) and the history survives.

This module has no network code. server.py asks Meta; this module reads the answer, stores it and shapes it for Reports."""
import json
from datetime import datetime, timezone, timedelta, date

TYPES = {'url_button': 'url', 'unique_url_button': 'unique', 'quick_reply_button': 'taps'}
WINDOW_DAYS = 7          # Meta credits clicks to a message for about a week after it was sent
SCHEMA = """CREATE TABLE IF NOT EXISTS meta_clicks(template_id TEXT NOT NULL,day TEXT NOT NULL,name TEXT,sent INTEGER DEFAULT 0,delivered INTEGER DEFAULT 0,read INTEGER DEFAULT 0,
  url INTEGER DEFAULT 0,unique_url INTEGER DEFAULT 0,taps INTEGER DEFAULT 0,buttons TEXT,PRIMARY KEY(template_id,day));"""


def _int(v):
    try: return max(0, int(v))
    except (TypeError, ValueError): return 0


def parse(response):
    """Data points from one Meta answer: [{'template_id','day','sent','delivered','read','buttons':{label:{'url','unique','taps'}}}]."""
    blocks = (response or {}).get('data')
    if blocks is None: blocks = ((response or {}).get('template_analytics') or {}).get('data')
    out = []
    for block in blocks or []:
        for p in block.get('data_points') or []:
            try: day = datetime.fromtimestamp(int(p.get('start')), timezone.utc).date().isoformat()
            except (TypeError, ValueError, OverflowError, OSError): continue
            if not p.get('template_id'): continue
            buttons = {}
            for k in p.get('clicked') or []:
                kind = TYPES.get(str(k.get('type') or '').lower())
                if not kind: continue
                label = str(k.get('button_content') or 'Button')[:60]
                b = buttons.setdefault(label, {'url': 0, 'unique': 0, 'taps': 0}); b[kind] += _int(k.get('count'))
            for b in buttons.values():                      # Meta may give only the total or only the unique count for a link button: fill the other in so every total adds up
                if b['url'] and not b['unique']: b['unique'] = b['url']
                elif b['unique'] and not b['url']: b['url'] = b['unique']
            out.append({'template_id': str(p['template_id']), 'day': day, 'sent': _int(p.get('sent')), 'delivered': _int(p.get('delivered')), 'read': _int(p.get('read')), 'buttons': buttons})
    return out


def save(c, points, names):
    """Store points. A day's numbers only ever go up: Meta zeroes read and click counts a week after sending, and that must not erase history."""
    n = 0
    for p in points:
        old = c.execute('SELECT * FROM meta_clicks WHERE template_id=? AND day=?', (p['template_id'], p['day'])).fetchone()
        buttons = {}
        if old and old['buttons']:
            try: buttons = json.loads(old['buttons'])
            except ValueError: buttons = {}
        for label, b in p['buttons'].items():
            cur = buttons.setdefault(label, {'url': 0, 'unique': 0, 'taps': 0})
            for k in cur: cur[k] = max(cur[k], b.get(k, 0))
        sums = {k: sum(b.get(k, 0) for b in buttons.values()) for k in ('url', 'unique', 'taps')}
        vals = {'sent': p['sent'], 'delivered': p['delivered'], 'read': p['read']}
        if old:
            vals = {k: max(v, old[k] or 0) for k, v in vals.items()}
        name = names.get(p['template_id']) or (old['name'] if old else '') or 'Template'
        c.execute('INSERT OR REPLACE INTO meta_clicks(template_id,day,name,sent,delivered,read,url,unique_url,taps,buttons) VALUES(?,?,?,?,?,?,?,?,?,?)',
                  (p['template_id'], p['day'], name, vals['sent'], vals['delivered'], vals['read'], sums['url'], sums['unique'], sums['taps'], json.dumps(buttons)))
        n += 1
    return n


def settings(c):
    return dict(c.execute('SELECT key,value FROM settings').fetchall())


def is_on(c):
    return settings(c).get('insights_on') == 'yes'


def _load(c, d0, d1, names=None):
    q = 'SELECT * FROM meta_clicks WHERE day>=? AND day<=?'; args = [d0, d1]
    if names is not None:
        if not names: return []
        q += ' AND name IN (' + ','.join('?' * len(names)) + ')'; args += list(names)
    out = []
    for r in c.execute(q + ' ORDER BY day', args):
        x = dict(r)
        try: x['buttons'] = json.loads(x['buttons'] or '{}')
        except ValueError: x['buttons'] = {}
        out.append(x)
    return out


def _totals(rows):
    t = {'sent': 0, 'delivered': 0, 'read': 0, 'url': 0, 'unique': 0, 'taps': 0}
    for r in rows:
        t['sent'] += r['sent']; t['delivered'] += r['delivered']; t['read'] += r['read']; t['url'] += r['url']; t['unique'] += r['unique_url']; t['taps'] += r['taps']
    # Meta may report only "unique" or only "total"; show whichever it gave for the other too
    t['clicks'] = t['url'] or t['unique']; t['people'] = t['unique'] or t['url']
    return t


def _rate(a, b): return (a / b) if b else None


def by_template(rows):
    g = {}
    for r in rows:
        t = g.setdefault(r['name'], {'name': r['name'], 'sent': 0, 'delivered': 0, 'read': 0, 'url': 0, 'unique': 0, 'taps': 0})
        for k, v in (('sent', r['sent']), ('delivered', r['delivered']), ('read', r['read']), ('url', r['url']), ('unique', r['unique_url']), ('taps', r['taps'])): t[k] += v
    out = []
    for t in g.values():
        t['clicks'] = t['url'] or t['unique']; t['people'] = t['unique'] or t['url']; t['rate'] = _rate(t['people'], t['delivered'])
        out.append(t)
    return sorted(out, key=lambda x: (-x['clicks'], -x['sent']))


def by_button(rows):
    g = {}
    for r in rows:
        for label, b in r['buttons'].items():
            e = g.setdefault((r['name'], label), {'template': r['name'], 'label': label, 'url': 0, 'unique': 0, 'taps': 0})
            for k in ('url', 'unique', 'taps'): e[k] += b.get(k, 0)
    out = []
    for e in g.values():
        e['kind'] = 'link' if (e['url'] or e['unique']) else 'reply'; e['clicks'] = e['url'] or e['unique'] or e['taps']; e['people'] = e['unique'] or e['url'] or e['taps']
        out.append(e)
    return sorted(out, key=lambda x: -x['clicks'])


def attribute(c, rows):
    """Which campaign each template-day of clicks belongs to.
    Meta counts per template and day, not per campaign, so a day's clicks go to the campaign that sent that template most recently
    (within the last week). {campaign id: {day: {'url','unique','taps','shared'}}}. 'shared' = another campaign sent the same template in that week, so the split is an estimate."""
    names = sorted({r['name'] for r in rows})
    if not names: return {}
    marks = ','.join('?' * len(names))
    sends = {}
    for r in c.execute(f"SELECT d.campaign cid,p.template tname,substr(d.created,1,10) day,COUNT(*) n FROM deliveries d JOIN campaigns p ON p.id=d.campaign "
                       f"WHERE p.template IN ({marks}) AND d.status<>'cancelled' GROUP BY d.campaign,substr(d.created,1,10)", names):
        sends.setdefault(r['tname'], []).append((r['day'], r['cid'], r['n']))
    out = {}
    for r in rows:
        ev = sorted(sends.get(r['name'], []))
        if not ev: continue
        day = date.fromisoformat(r['day']); lo = (day - timedelta(days=WINDOW_DAYS)).isoformat()
        recent = [e for e in ev if lo <= e[0] <= r['day']]
        if not recent: continue
        last = max(e[0] for e in recent); latest = [e for e in recent if e[0] == last]
        shared = len({e[1] for e in recent}) > 1
        total = sum(e[2] for e in latest) or 1
        for _, cid, n in latest:
            share = n / total; slot = out.setdefault(cid, {}).setdefault(r['day'], {'url': 0, 'unique': 0, 'taps': 0, 'shared': False})
            slot['url'] += round(r['url'] * share); slot['unique'] += round(r['unique_url'] * share); slot['taps'] += round(r['taps'] * share); slot['shared'] = slot['shared'] or shared
    return out


def _sum_attr(days):
    url = sum(v['url'] for v in days.values()); uniq = sum(v['unique'] for v in days.values()); taps = sum(v['taps'] for v in days.values())
    return {'clicks': url or uniq, 'people': uniq or url, 'taps': taps, 'shared': any(v['shared'] for v in days.values())}


def status(c):
    s = settings(c)
    return {'on': s.get('insights_on') == 'yes', 'since': s.get('insights_since', ''), 'last_sync': s.get('insights_sync', ''), 'error': s.get('insights_error', '')}


def overlay(rep, c, per, flt, bucket, gran, tz):
    """Put Meta's clicks into a finished report (replacing the zeros that come from not counting links on this computer).
    Sets rep['clicks_source'] to 'meta', 'own' (links counted by Verdant earlier) or 'none'."""
    own = bool(rep['links']['tracked'])
    st = status(c); meta = {'on': st['on'], 'since': st['since'], 'last_sync': st['last_sync'], 'error': st['error'], 'scope': 'all', 'totals': None, 'prev': None, 'days': [],
                            'templates': [], 'buttons': [], 'note': ''}
    rep['links']['meta'] = meta
    if not st['on']:
        rep['clicks_source'] = 'own' if own else 'none'; return rep
    names = None
    if flt.get('campaign'):
        r = c.execute('SELECT template FROM campaigns WHERE id=?', (int(flt['campaign']),)).fetchone()
        names = [r['template']] if r and r['template'] else []
        meta['scope'] = 'campaign'
    elif flt.get('list'):
        meta['scope'] = 'list'; meta['note'] = "Meta counts clicks for each message template, not for each list, so these numbers cover everyone."
    rows = _load(c, per['from'], per['to'], names)
    cur = _totals(rows); meta['totals'] = cur
    meta['days'] = [{'date': d, 'url': sum(r['url'] for r in g), 'unique': sum(r['unique_url'] for r in g), 'taps': sum(r['taps'] for r in g)}
                    for d, g in _by_day(rows)]
    meta['templates'] = by_template(rows); meta['buttons'] = by_button(rows)
    pr = None
    if per.get('prev'):
        pr = _totals(_load(c, per['prev']['from'], per['prev']['to'], names)); meta['prev'] = pr
    k = rep['kpis']['cur']
    k['clicks'] = cur['clicks']; k['clickers'] = cur['people']; k['click_rate'] = _rate(cur['people'], cur['delivered'] or k['delivered'])
    if rep['kpis']['prev'] is not None and pr is not None:
        p = rep['kpis']['prev']; p['clicks'] = pr['clicks']; p['clickers'] = pr['people']; p['click_rate'] = _rate(pr['people'], pr['delivered'] or p['delivered'])
    # chart: clicks per day (or week) on the same buckets as everything else
    by_bucket = {b['date']: b for b in rep['daily']}
    for b in rep['daily']: b['clicks'] = 0
    for r in rows:
        b = by_bucket.get(bucket(date.fromisoformat(r['day']), gran).isoformat())
        if b is not None: b['clicks'] += r['url'] or r['unique_url']
    if rep['prev_daily'] and per.get('prev'):
        p0 = date.fromisoformat(per['prev']['from']); step = 7 if gran == 'week' else 1; start = bucket(p0, gran)
        for b in rep['prev_daily']: b['clicks'] = 0
        for r in _load(c, per['prev']['from'], per['prev']['to'], names):
            i = (bucket(date.fromisoformat(r['day']), gran) - start).days // step
            if 0 <= i < len(rep['prev_daily']): rep['prev_daily'][i]['clicks'] += r['url'] or r['unique_url']
    # campaigns: an estimate of which campaign each template-day of clicks belongs to
    attr = attribute(c, rows)
    for camp in rep['campaigns']:
        a = _sum_attr(attr.get(camp['id'], {}))
        camp['clicks'] = a['clicks']; camp['clickers'] = a['people']; camp['click_rate'] = _rate(a['people'], camp['delivered']); camp['clicks_shared'] = a['shared']
    for lst in rep['lists']: lst['clicks'] = None; lst['clickers'] = None; lst['click_rate'] = None
    for e in rep['engaged']: e['clicks'] = None
    rep['links']['clicks'] = cur['clicks']; rep['links']['clickers'] = cur['people']
    rep['clicks_source'] = 'meta'
    return rep


def _by_day(rows):
    g = {}
    for r in rows: g.setdefault(r['day'], []).append(r)
    return sorted(g.items())


def for_campaign(c, camp):
    """Meta's click numbers for one campaign (an estimate when the same template was sent by other campaigns that week)."""
    st = status(c)
    out = {'on': st['on'], 'template': camp['template'] or '', 'clicks': None, 'people': None, 'taps': None, 'shared': False, 'days': {}, 'buttons': []}
    if not st['on'] or not camp['template']: return out
    rows = _load(c, '0000-01-01', '9999-12-31', [camp['template']])
    attr = attribute(c, rows).get(camp['id'], {})
    a = _sum_attr(attr)
    out.update({'clicks': a['clicks'], 'people': a['people'], 'taps': a['taps'], 'shared': a['shared'], 'days': attr})
    # buttons: scaled to this campaign's share of each day, so the table adds up to the headline number
    btn = {}
    for r in rows:
        mine = attr.get(r['day'])
        if not mine: continue
        share = 0
        for key, col in (('url', 'url'), ('unique', 'unique_url'), ('taps', 'taps')):
            if r[col]: share = mine[key] / r[col]; break
        for label, b in r['buttons'].items():
            e = btn.setdefault(label, {'label': label, 'url': 0, 'unique': 0, 'taps': 0})
            for k in ('url', 'unique', 'taps'): e[k] += round(b.get(k, 0) * share)
    out['buttons'] = [{**e, 'kind': 'link' if (e['url'] or e['unique']) else 'reply', 'clicks': e['url'] or e['unique'] or e['taps']}
                      for e in sorted(btn.values(), key=lambda x: -(x['url'] or x['unique'] or x['taps']))]
    return out
