"""Meta's sending limit for one WhatsApp number.

Meta lets a number start conversations with a limited number of DIFFERENT people in any rolling 24 hours
(250 until the business is verified or has built up quality). Everyone messaged with a template uses one slot
from the moment of their newest message until 24 hours later. This module works out, from Verdant's own
delivery log, how many slots are used, who holds them, when they free up, what scheduled campaigns will
get through, and which people were turned away because the limit was hit.

It only reads the database; server.py supplies the limit itself and the audience of a campaign.
"""
import io, json, re
from datetime import datetime, timedelta, timezone

TIERS = {'TIER_50': 50, 'TIER_250': 250, 'TIER_1K': 1000, 'TIER_2K': 2000, 'TIER_10K': 10000, 'TIER_100K': 100000, 'TIER_UNLIMITED': None}
DEFAULT_CAP = 250
WINDOW = timedelta(hours=24)
MARGIN = timedelta(minutes=2)            # a little slack after a slot frees up, because Meta's clock is not ours
AMBER_AT = 0.70                          # amber once this share of the slots is used
COUNTED = ('accepted', 'sent', 'delivered', 'read')
LIMIT_CODE = '131048'
REASONS = {'131048': 'limit', '131026': 'not_whatsapp', '131042': 'payment', '131049': 'ecosystem', '130472': 'experiment'}


def _p(s):
    t = datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)

def code(error):
    m = re.search(r'\b(1[3]\d{4})\b', error or '')
    return m.group(1) if m else ''

def resolve_cap(settings):
    """(limit, where it came from). None means unlimited."""
    manual = str(settings.get('limit_cap') or '').strip()
    if manual.isdigit() and int(manual) > 0: return int(manual), 'manual'
    tier = settings.get('limit_tier') or ''
    if tier in TIERS: return TIERS[tier], 'meta'
    return DEFAULT_CAP, 'default'

def level(used, cap):
    if cap is None: return 'green'
    if used >= cap: return 'red'
    return 'amber' if used >= AMBER_AT * cap else 'green'

def history(c, since):
    """phone -> time of their newest counted template message since `since`, and who/what it was."""
    hist, meta = {}, {}
    q = """SELECT d.phone,d.created,d.campaign,p.name cname,ct.name FROM deliveries d JOIN campaigns p ON p.id=d.campaign
           LEFT JOIN contacts ct ON ct.phone=d.phone WHERE d.status IN (?,?,?,?) AND COALESCE(p.template,'')!='' AND d.created>=? ORDER BY d.created,d.id"""
    for r in c.execute(q, (*COUNTED, since.isoformat())):
        hist[r['phone']] = _p(r['created'])
        meta[r['phone']] = {'name': r['name'] or '', 'campaign': r['campaign'], 'campaign_name': r['cname'] or '', 'at': r['created']}
    return hist, meta

def window(hist, t):
    return {ph for ph, lt in hist.items() if lt + WINDOW > t}

def slots(c, now):
    hist, meta = history(c, now - WINDOW)
    out = []
    for ph, t in hist.items():
        if t + WINDOW <= now: continue
        out.append({'phone': ph, **meta[ph], 'frees_at': (t + WINDOW).isoformat()})
    out.sort(key=lambda s: (s['frees_at'], s['phone']))
    return out

def next_free(slot_list, n=6):
    """Slots freeing up soon, grouped within ten minutes of each other."""
    groups = []
    for s in slot_list:
        k = int(_p(s['frees_at']).timestamp() // 600)
        if groups and groups[-1]['k'] == k: groups[-1]['count'] += 1; groups[-1]['at'] = s['frees_at']
        else: groups.append({'k': k, 'at': s['frees_at'], 'count': 1})
    return [{'at': g['at'], 'count': g['count']} for g in groups[:n]]

def summary(c, now, cap):
    sl = slots(c, now); used = len(sl)
    return {'cap': cap, 'used': used, 'left': None if cap is None else max(0, cap - used), 'level': level(used, cap),
            'pct': 0 if not cap else min(100, round(100 * used / cap)), 'next_free': next_free(sl)}

def best_time(hist, phones, cap, now):
    """Earliest moment when everyone in `phones` can be messaged. (time or None, free slots then). None = they can never fit in one go."""
    if cap is None: return now, None
    for t in [now] + sorted({lt + WINDOW + MARGIN for lt in hist.values() if lt + WINDOW + MARGIN > now}):
        inwin = window(hist, t)
        fresh = [ph for ph in phones if ph not in inwin]
        if cap - len(inwin) >= len(fresh): return t, cap - len(inwin)
    return None, 0

def _send(hist, phones, cap, t):
    """Pretend `phones` are messaged at `t`. Returns how many get through; updates `hist` with the people who do."""
    inwin = window(hist, t)
    again = [ph for ph in phones if ph in inwin]                       # already holding a slot: no new slot needed
    fresh = [ph for ph in phones if ph not in inwin]
    room = len(fresh) if cap is None else max(0, cap - len(inwin))
    take = fresh[:room]
    for ph in again + take: hist[ph] = t
    return {'audience': len(phones), 'needed': len(fresh), 'room': room, 'through': len(again) + len(take)}

def forecast(c, now, cap, audience):
    """What every scheduled template campaign will get through, one after the other, plus a best time for the ones that will not fit."""
    hist, _ = history(c, now - WINDOW)
    hist = {ph: t for ph, t in hist.items() if t + WINDOW > now}
    out = {}
    q = "SELECT id,name,tag,next_run FROM campaigns WHERE status='scheduled' AND COALESCE(template,'')!='' ORDER BY next_run,id"
    for camp in c.execute(q).fetchall():
        try: at = max(_p(camp['next_run']), now)
        except (TypeError, ValueError): at = now
        phones = audience(c, camp['tag'])
        before = dict(hist)
        r = _send(hist, phones, cap, at)
        r.update({'id': camp['id'], 'name': camp['name'], 'at': (_p(camp['next_run']) if camp['next_run'] else at).isoformat(), 'mode': 'forecast'})
        if r['through'] < r['audience']:
            best, room = best_time(before, phones, cap, at)
            r.update({'best_at': best.isoformat() if best else None, 'best_room': room, 'too_big': best is None})
        out[camp['id']] = r
    return out, hist

def blocked(c):
    """People whose newest message attempt failed only because the limit was hit (people reached afterwards are left out)."""
    rows = c.execute("""SELECT d.phone,d.created,d.campaign,p.name cname FROM deliveries d JOIN campaigns p ON p.id=d.campaign
                        WHERE d.status='failed' AND d.error LIKE ? ORDER BY d.created,d.id""", ('%' + LIMIT_CODE + '%',)).fetchall()
    phones = sorted({r['phone'] for r in rows})
    newest = {}
    for i in range(0, len(phones), 500):
        ch = phones[i:i + 500]
        for r in c.execute('SELECT phone,status,error FROM deliveries WHERE phone IN (%s) AND status NOT IN (?,?,?,?) ORDER BY created,id' % ','.join('?' * len(ch)), (*ch, 'queued', 'sending', 'cancelled', 'skipped')):
            newest[r['phone']] = (r['status'], code(r['error']))
    still = {ph for ph in phones if newest.get(ph) == ('failed', LIMIT_CODE)}
    contacts = {r['phone']: r for r in c.execute('SELECT id,name,phone,consent,unsubscribed FROM contacts')}
    people, hidden = {}, 0
    for r in rows:
        ph = r['phone']
        if ph not in still: continue
        ct = contacts.get(ph)
        if not ct: continue                                            # the person was deleted from Verdant
        if ct['unsubscribed']: hidden += 1; continue
        p = people.setdefault(ph, {'contact_id': ct['id'], 'name': ct['name'] or '', 'phone': ph, 'status': 'opted_in' if ct['consent'] else 'pending', 'campaigns': []})
        p['campaigns'] = [x for x in p['campaigns'] if x['id'] != r['campaign']] + [{'id': r['campaign'], 'name': r['cname'] or '', 'at': r['created']}]
    out = []
    for p in people.values():
        p['campaigns'].sort(key=lambda x: x['at'], reverse=True); p['last_at'] = p['campaigns'][0]['at']; out.append(p)
    out.sort(key=lambda p: p['last_at'], reverse=True)
    return {'people': out, 'total': len(out), 'reached_later': len(phones) - len(still), 'opted_out': hidden}

def _level(score):
    return 'green' if score >= 90 else 'amber' if score >= 60 else 'red'

def scores(c, now, cap, audience):
    """A deliverability score for every campaign: how much of it got (or will get) through."""
    fc, hist = forecast(c, now, cap, audience)
    counts = {}
    for r in c.execute('SELECT campaign,status,error,COUNT(*) n FROM deliveries GROUP BY campaign,status,error'):
        d = counts.setdefault(r['campaign'], {'ok': 0, 'waiting': 0, 'failed': {}})
        if r['status'] in COUNTED: d['ok'] += r['n']
        elif r['status'] in ('queued', 'sending'): d['waiting'] += r['n']
        elif r['status'] in ('failed', 'uncertain'):
            k = REASONS.get(code(r['error']), 'other'); d['failed'][k] = d['failed'].get(k, 0) + r['n']
    bl = blocked(c); by_campaign = {}
    for p in bl['people']:
        for x in p['campaigns']: by_campaign.setdefault(x['id'], []).append(p['phone'])
    live = {ph: t for ph, t in history(c, now - WINDOW)[0].items() if t + WINDOW > now}
    out = {}
    for camp in c.execute('SELECT id,name,status,tag,template FROM campaigns ORDER BY id').fetchall():
        d = counts.get(camp['id']); failed = sum(d['failed'].values()) if d else 0
        attempted = (d['ok'] + failed) if d else 0
        r = None
        if attempted:
            score = round(100 * d['ok'] / attempted)
            if d['ok'] < attempted and score == 100: score = 99
            r = {'mode': 'actual', 'score': score, 'level': _level(score), 'attempted': attempted, 'ok': d['ok'], 'waiting': d['waiting'], 'failed': d['failed']}
            lim = by_campaign.get(camp['id'], [])
            if lim and cap is not None:
                best, room = best_time(live, lim, cap, now)
                r.update({'blocked': len(lim), 'best_at': best.isoformat() if best else None, 'best_room': room, 'too_big': best is None})
        elif camp['status'] == 'scheduled' and camp['id'] in fc:
            f = fc[camp['id']]; score = round(100 * f['through'] / f['audience']) if f['audience'] else None
            if score is not None:
                if f['through'] < f['audience'] and score == 100: score = 99
                r = {**f, 'score': score, 'level': _level(score)}
        elif camp['status'] == 'draft' and (camp['template'] or ''):
            try: phones = audience(c, camp['tag'])
            except Exception: phones = []
            if phones:
                f = _send(dict(live), phones, cap, now); score = round(100 * f['through'] / f['audience'])
                r = {**f, 'mode': 'if_now', 'at': now.isoformat(), 'score': score, 'level': _level(score)}
                if f['through'] < f['audience']:
                    best, room = best_time(live, phones, cap, now); r.update({'best_at': best.isoformat() if best else None, 'best_room': room, 'too_big': best is None})
        if r: out[camp['id']] = r
    return out

def blocked_xlsx(people):
    """The blocked people as an Excel file (bytes)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = 'Blocked by the limit'
    ws.append(['Name', 'Phone', 'Status', 'Campaign', 'Blocked at', 'Other campaigns'])
    for p in people:
        first = p['campaigns'][0]
        ws.append([p['name'], p['phone'], p['status'].replace('_', ' '), first['name'], first['at'][:19].replace('T', ' '), ', '.join(x['name'] for x in p['campaigns'][1:])])
    for cell in ws[1]: cell.font = Font(bold=True, color='FFFFFF'); cell.fill = PatternFill('solid', fgColor='176B4A')
    for col, w in zip('ABCDEF', (26, 18, 12, 28, 20, 40)): ws.column_dimensions[col].width = w
    ws.freeze_panes = 'A2'
    for row in ws.iter_rows(min_row=2, min_col=1, max_col=6):
        for cell in row:
            if isinstance(cell.value, str) and cell.value[:1] in ('=', '+', '-', '@'): cell.value = "'" + cell.value
        row[1].number_format = '@'
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()
