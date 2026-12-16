"""Verdant reports: the numbers behind the Reports page and its PDF / XLSX exports.

Everything here is a plain function over a sqlite connection (rows as sqlite3.Row), so it can be tested without a server.
Rates are always fractions between 0 and 1 (or None when there is nothing to divide by).
"""
import bisect
import json
import re
from datetime import date, datetime, time as dtime, timedelta, timezone

import buttonclicks
import ga4
import spend

SENT_OK = ('accepted', 'sent', 'delivered', 'read')
ATTEMPTED = ('accepted', 'sent', 'delivered', 'read', 'failed')      # messages we really tried to send
DELIVERED = ('delivered', 'read')
REPLY_WINDOW = timedelta(days=7)                                      # a reply within a week of the message counts for it
PRESETS = {'today': 1, '7': 7, '14': 14, '30': 30, '60': 60, '90': 90, '180': 180, '365': 365}
STATUS_GROUPS = {
    'read': ('read',), 'delivered': ('delivered',), 'arrived': ('delivered', 'read'), 'sent': ('accepted', 'sent'), 'failed': ('failed',),
    'pending': ('queued', 'sending'), 'other': ('skipped', 'cancelled', 'uncertain'),
}
FAILED_LIKE = ('failed',)

# What Meta's error codes mean, in plain words: (short title, what to do).
ERRORS = {
    131026: ('Not reachable on WhatsApp', 'The number is not on WhatsApp, has not accepted WhatsApp’s terms yet, is a landline, or runs an old app. Check the number; take it off your list if it keeps failing.'),
    131047: ('24-hour window closed', 'Free text only works within 24 hours of their last message. Use an approved template instead.'),
    131048: ('Spam rate limit', 'WhatsApp slowed your number because too many people reported or blocked messages. Send less often and only to people who want it.'),
    131049: ('Meta held back this marketing message', 'To keep people from being flooded, Meta decides per person whether to deliver marketing messages. Trying again on another day sometimes works.'),
    131050: ('Person opted out of marketing', 'This person asked WhatsApp not to receive marketing from businesses.'),
    131051: ('Unsupported message type', 'WhatsApp could not deliver this kind of message to that phone.'),
    131052: ('Media could not be downloaded', 'The person’s phone could not load the picture or file. Try again later.'),
    131053: ('Media could not be uploaded', 'The picture or file was rejected. Check its type and size.'),
    131056: ('Too many messages to this person', 'You sent this person too many messages in a short time. Wait before messaging them again.'),
    130429: ('Sending too fast', 'You hit the speed limit of your number. Verdant slows down automatically; try again shortly.'),
    131000: ('Something went wrong at WhatsApp', 'Temporary problem on WhatsApp’s side. Try again later.'),
    131008: ('Required information is missing', 'The message was missing a required value. Check the template fields.'),
    131009: ('A value in the message is not valid', 'WhatsApp did not accept one of the values, for example a product ID that is not in the catalogue linked to this number.'),
    132000: ('Template fields do not match', 'The number of values sent does not match the template.'),
    132001: ('Template not found', 'The template does not exist in that language or was deleted.'),
    132005: ('Translated text too long', 'The translated message is too long.'),
    132007: ('Template broke WhatsApp’s policy', 'WhatsApp refused the template content.'),
    132012: ('Template value format is wrong', 'A value does not follow the template’s format.'),
    132015: ('Template is paused', 'WhatsApp paused this template because of poor quality. Edit it or use another one.'),
    132016: ('Template is disabled', 'WhatsApp disabled this template. Create a new one.'),
    133010: ('Number not registered', 'The sending number is not registered with WhatsApp.'),
    190: ('Access token expired', 'Create a new access token in Meta and paste it in Settings.'),
    100: ('A value in the message is not valid', 'WhatsApp did not accept one of the values.'),
}


BOT_WORDS = ('bot', 'crawl', 'spider', 'preview', 'facebookexternalhit', 'whatsapp', 'curl/', 'wget', 'python', 'go-http', 'okhttp', 'java/',
             'headless', 'slurp', 'scanner', 'monitor', 'proofpoint', 'mimecast', 'barracuda', 'node-fetch', 'axios', 'httpclient')


def looks_like_bot(agent):
    """Programs that open links on their own (previews, security scanners) must not count as people clicking."""
    a = str(agent or '').lower().strip()
    return not a or any(w in a for w in BOT_WORDS)


# ---------- dates ----------

def parse_dt(value):
    """Aware datetime from an ISO string (Verdant stores UTC). None for empty or unreadable text."""
    if not value: return None
    try:
        d = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _date(value):
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        raise ValueError('Choose dates like 2026-11-30.')


def period(q, tz, first_iso=None, now=None):
    """The window a report covers: whole local days, plus the equally long window just before it for comparison."""
    now = now or datetime.now(tz)
    today = now.astimezone(tz).date()
    key = str(q.get('days') or '').strip().lower()
    if q.get('from') or q.get('to'):
        d0 = _date(q.get('from') or q.get('to')); d1 = _date(q.get('to') or q.get('from'))
        if d0 > d1: d0, d1 = d1, d0
        if (d1 - d0).days > 3650: raise ValueError('Choose a period of at most ten years.')
        key = 'custom'
    elif key == 'all':
        first = parse_dt(first_iso)
        d0 = first.astimezone(tz).date() if first else today
        d1 = today
    else:
        n = PRESETS.get(key, 30)
        key = key if key in PRESETS else '30'
        d1 = today; d0 = today - timedelta(days=n - 1)
    n = (d1 - d0).days + 1
    at = lambda d: datetime.combine(d, dtime.min, tz).astimezone(timezone.utc).isoformat()
    out = {'key': key, 'from': d0.isoformat(), 'to': d1.isoformat(), 'days': n, 'start': at(d0), 'end': at(d1 + timedelta(days=1)),
           'granularity': 'day' if n <= 120 else 'week', 'prev': None}
    if key != 'all':
        p1 = d0 - timedelta(days=1); p0 = p1 - timedelta(days=n - 1)
        out['prev'] = {'from': p0.isoformat(), 'to': p1.isoformat(), 'start': at(p0), 'end': at(d0)}
    return out


def _bucket(d, granularity):
    return d - timedelta(days=d.weekday()) if granularity == 'week' else d


def _buckets(d0, d1, granularity):
    out = []; d = _bucket(d0, granularity); step = 7 if granularity == 'week' else 1
    while d <= d1:
        out.append(d); d += timedelta(days=step)
    return out


# ---------- reasons ----------

def failure_info(error):
    """(code or None, short title, advice) for the text stored with a failed message."""
    text = str(error or '').strip()
    if not text: return None, 'No reason given', ''
    code, title = None, ''
    if text.startswith('['):
        try:
            first = (json.loads(text) or [{}])[0]
            code = int(first.get('code')) if str(first.get('code', '')).isdigit() else None
            title = str(first.get('title') or first.get('message') or '')
        except (ValueError, TypeError, AttributeError, IndexError):
            pass
    if code is None:
        m = re.search(r'\(#(\d+)\)', text) or re.match(r'^\s*#?(\d{3,6})\b', text)
        if m: code = int(m.group(1))
    if code in ERRORS: return code, ERRORS[code][0], ERRORS[code][1]
    clean = re.sub(r'^\(#\d+\)\s*', '', title or text)[:90]
    return code, clean or 'Unknown reason', ''


def _klass(status):
    if status == 'read': return 'read'
    if status == 'delivered': return 'delivered'
    if status in ('accepted', 'sent'): return 'sent'
    if status == 'failed': return 'failed'
    if status in ('queued', 'sending'): return 'pending'
    return 'other'


def _rate(a, b):
    return round(a / b, 4) if b else None


def norm_phone(p):
    """One spelling per number (digits only, country code first), so +355 69 123 4567, 0691234567 and 355691234567 count as the same person."""
    d = re.sub(r'\D', '', str(p or ''))
    if d.startswith('00'): d = d[2:]
    elif d.startswith('0'): d = '355' + d[1:]
    elif len(d) in (8, 9) and d[:1] in ('6', '4'): d = '355' + d
    return d


def failed_numbers(c, flt, rows, end):
    """The numbers that count as failed: the same number failing again in a retry is one number, and a number that a later attempt reached is no longer failed.
    With one campaign picked, that campaign's own failed numbers (each counted once). Otherwise a number counts when its newest attempt, up to `end`, failed."""
    if flt.get('campaign'):
        return {norm_phone(r['phone']) for r in rows if r['status'] == 'failed'}
    extra, args = _where({'tests': flt.get('tests')})
    newest = {}
    sql = ('SELECT d.phone,d.status FROM deliveries d JOIN campaigns p ON p.id=d.campaign WHERE d.created<? AND d.status IN (%s)' % ','.join('?' * len(ATTEMPTED))
           + extra + ' ORDER BY d.created,d.id')
    for r in c.execute(sql, [end, *ATTEMPTED] + args): newest[norm_phone(r['phone'])] = r['status']
    return {ph for ph, st in newest.items() if st == 'failed'}


# ---------- loading ----------

def _where(flt, alias_d='d', alias_p='p'):
    sql, args = '', []
    if not flt.get('tests'): sql += f" AND COALESCE({alias_p}.kind,'')<>'Test'"
    if flt.get('campaign'): sql += f' AND {alias_d}.campaign=?'; args.append(int(flt['campaign']))
    if flt.get('list'): sql += f' AND {alias_d}.contact IN (SELECT contact_id FROM list_members WHERE list_id=?)'; args.append(int(flt['list']))
    return sql, args


def load_rows(c, start, end, flt):
    extra, args = _where(flt)
    sql = ('SELECT d.id,d.campaign,d.contact,d.phone,d.status,d.error,d.created,d.delivered_at,d.read_at,p.name cname,p.kind,p.template,p.tag '
           'FROM deliveries d JOIN campaigns p ON p.id=d.campaign WHERE d.created>=? AND d.created<?' + extra + ' ORDER BY d.created,d.id')
    rows = []
    for r in c.execute(sql, [start, end] + args):
        x = dict(r); x['ts'] = (parse_dt(x['created']) or datetime.fromtimestamp(0, timezone.utc)); rows.append(x)
    return rows


def reply_map(c, rows, since_iso):
    """{delivery id: datetime of the first reply within a week}, using inbound messages of the people we wrote to."""
    if not rows: return {}
    phones = {r['phone'] for r in rows}
    last = max(r['ts'] for r in rows) + REPLY_WINDOW
    times = {}
    for m in c.execute("SELECT phone,created FROM messages WHERE direction='in' AND created>=? AND created<?", (since_iso, last.isoformat())):
        if m['phone'] in phones:
            t = parse_dt(m['created'])
            if t: times.setdefault(m['phone'], []).append(t)
    for v in times.values(): v.sort()
    out = {}
    for r in rows:
        if r['status'] not in DELIVERED: continue
        ts = times.get(r['phone'])
        if not ts: continue
        i = bisect.bisect_left(ts, r['ts'])
        if i < len(ts) and ts[i] < r['ts'] + REPLY_WINDOW: out[r['id']] = ts[i]
    return out


def load_clicks(c, rows):
    """Tracked-link clicks for these deliveries: ({delivery id: [human click datetimes]}, bot hits, link rows)."""
    ids = [r['id'] for r in rows]
    humans, links, bots = {}, [], 0
    if not ids: return humans, bots, links
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]; marks = ','.join('?' * len(chunk))
        for l in c.execute(f'SELECT id,delivery,campaign,contact,phone,url,label FROM links WHERE delivery IN ({marks})', chunk): links.append(dict(l))
    by_link = {l['id']: l for l in links}
    for i in range(0, len(links), 500):
        chunk = [l['id'] for l in links[i:i + 500]]; marks = ','.join('?' * len(chunk))
        for k in c.execute(f'SELECT link,at,bot FROM link_clicks WHERE link IN ({marks}) ORDER BY at', chunk):
            if k['bot']: bots += 1; continue
            t = parse_dt(k['at'])
            if t: humans.setdefault(by_link[k['link']]['delivery'], []).append(t)
    return humans, bots, links


def _summarize(rows, replies, clicks, fset=None):
    """`fset` (see failed_numbers) turns 'failed' into the count of different failed numbers; without it 'failed' is this group's own failed messages.
    'failed_messages' is always the plain count of failed attempts."""
    s = {'targeted': 0, 'attempted': 0, 'delivered': 0, 'read': 0, 'replied': 0, 'failed': 0, 'failed_messages': 0, 'failed_campaigns': 0, 'pending': 0, 'skipped': 0, 'unclear': 0, 'on_the_way': 0,
         'clicks': 0, 'clickers': 0}
    people, clicker_ids, tried, bad, bad_camps = set(), set(), set(), set(), set()
    for r in rows:
        st = r['status']
        if st == 'cancelled': continue
        s['targeted'] += 1
        if st in ATTEMPTED: s['attempted'] += 1; tried.add(norm_phone(r['phone']))
        if st in DELIVERED: s['delivered'] += 1; people.add(r['phone'])
        if st == 'read': s['read'] += 1
        if st == 'failed':
            s['failed_messages'] += 1
            if fset is None or norm_phone(r['phone']) in fset: bad.add(norm_phone(r['phone'])); bad_camps.add(r['campaign'])
            if fset is None: s['failed'] += 1
        elif st in ('queued', 'sending'): s['pending'] += 1
        elif st == 'skipped': s['skipped'] += 1
        elif st == 'uncertain': s['unclear'] += 1
        elif st in ('accepted', 'sent'): s['on_the_way'] += 1
        if r['id'] in replies: s['replied'] += 1
        n = len(clicks.get(r['id'], ()))
        if n: s['clicks'] += n; clicker_ids.add(r['id'])
    s['clickers'] = len(clicker_ids); s['people'] = len(people)
    if fset is not None: s['failed'] = len(bad)
    s['failed_campaigns'] = len(bad_camps)
    s['delivery_rate'] = _rate(s['delivered'], s['attempted'])
    s['read_rate'] = _rate(s['read'], s['delivered'])
    s['reply_rate'] = _rate(s['replied'], s['delivered'])
    s['fail_rate'] = _rate(s['failed'], s['attempted'] if fset is None else len(tried))     # counting numbers, so it is a share of the different numbers we tried
    s['click_rate'] = _rate(s['clickers'], s['delivered'])
    return s


# ---------- the main report ----------

def audience_label(tag, list_names):
    tag = str(tag or '')
    if tag.startswith('list:'):
        return list_names.get(int(tag[5:]) if tag[5:].isdigit() else -1, 'A list that was removed')
    return tag or 'All contacts'


def build(c, per, flt, tz):
    """Everything the Reports page shows for one period."""
    list_names = {r['id']: r['name'] for r in c.execute('SELECT id,name FROM lists')}
    first = c.execute('SELECT MIN(created) FROM deliveries').fetchone()[0]
    rows = load_rows(c, per['start'], per['end'], flt)
    replies = reply_map(c, rows, per['start'])
    clicks, bots, links = load_clicks(c, rows)
    fset = failed_numbers(c, flt, rows, per['end'])
    cur = _summarize(rows, replies, clicks, fset); cur['bot_hits'] = bots
    prev, prev_daily = None, []
    d0, d1 = date.fromisoformat(per['from']), date.fromisoformat(per['to'])
    gran = per['granularity']
    if per.get('prev'):
        prows = load_rows(c, per['prev']['start'], per['prev']['end'], flt)
        preplies, pclicks = reply_map(c, prows, per['prev']['start']), load_clicks(c, prows)[0]
        prev = _summarize(prows, preplies, pclicks, failed_numbers(c, flt, prows, per['prev']['end']))
        # the previous period day by day, lined up with this one (day 1 against day 1, …)
        p0 = date.fromisoformat(per['prev']['from']); step = 7 if gran == 'week' else 1
        n = len(_buckets(d0, d1, gran)); start = _bucket(p0, gran)
        prev_daily = [{'attempted': 0, 'delivered': 0, 'read': 0, 'replied': 0, 'clicks': 0} for _ in range(n)]
        for r in prows:
            if r['status'] == 'cancelled': continue
            i = (_bucket(r['ts'].astimezone(tz).date(), gran) - start).days // step
            if not 0 <= i < n: continue
            b = prev_daily[i]
            if r['status'] in ATTEMPTED: b['attempted'] += 1
            if r['status'] in DELIVERED: b['delivered'] += 1
            if r['status'] == 'read': b['read'] += 1
            if r['id'] in preplies: b['replied'] += 1
            b['clicks'] += len(pclicks.get(r['id'], ()))
    series = {b: {'date': b.isoformat(), 'attempted': 0, 'read': 0, 'delivered': 0, 'sent': 0, 'failed': 0, 'other': 0, 'replied': 0, 'clicks': 0} for b in _buckets(d0, d1, gran)}
    heat = {k: [[0] * 24 for _ in range(7)] for k in ('attempted', 'delivered', 'read', 'replied')}
    by_camp, by_list, by_reason = {}, {}, {}
    last_fail, fail_camps = {}, {}      # per failed number: its newest failed message, and every campaign it failed in
    memberships = {}
    for m in c.execute('SELECT list_id,contact_id FROM list_members'): memberships.setdefault(m['contact_id'], []).append(m['list_id'])
    for r in rows:
        if r['status'] == 'cancelled': continue
        local = r['ts'].astimezone(tz); b = series.get(_bucket(local.date(), gran))
        k = _klass(r['status'])
        if b is not None:
            if r['status'] in ATTEMPTED: b['attempted'] += 1
            if k != 'failed': b[k if k in ('read', 'delivered', 'sent') else 'other'] += 1
            if r['id'] in replies: b['replied'] += 1
            b['clicks'] += len(clicks.get(r['id'], ()))
        if r['status'] in ATTEMPTED:
            wd, hr = local.weekday(), local.hour
            heat['attempted'][wd][hr] += 1
            if r['status'] in DELIVERED: heat['delivered'][wd][hr] += 1
            if r['status'] == 'read': heat['read'][wd][hr] += 1
            if r['id'] in replies: heat['replied'][wd][hr] += 1
        by_camp.setdefault(r['campaign'], []).append(r)
        for lid in memberships.get(r['contact'], ()): by_list.setdefault(lid, []).append(r)
        if r['status'] == 'failed' and norm_phone(r['phone']) in fset:
            ph = norm_phone(r['phone']); last_fail[ph] = r; fail_camps.setdefault(ph, set()).add(r['campaign'])
    # a number that failed in several campaigns (a retry failing again) is one failure: counted on its newest failed message
    for ph, r in last_fail.items():
        b = series.get(_bucket(r['ts'].astimezone(tz).date(), gran))
        if b is not None: b['failed'] += 1
        code, title, advice = failure_info(r['error'])
        e = by_reason.setdefault((code, title), {'code': code, 'title': title, 'advice': advice, 'count': 0, 'campaigns': set()})
        e['count'] += 1; e['campaigns'] |= fail_camps[ph]
    daily = [series[b] for b in sorted(series)]
    campaigns = []
    meta = {r['id']: dict(r) for r in c.execute('SELECT id,name,kind,template,tag,status,repeat,created FROM campaigns')}
    for cid, rs in by_camp.items():
        m = meta.get(cid, {}); s = _summarize(rs, replies, clicks)
        campaigns.append({'id': cid, 'name': m.get('name') or 'Campaign', 'kind': m.get('kind') or '', 'template': m.get('template') or '', 'status': m.get('status') or '',
                          'repeat': m.get('repeat') or 'once', 'audience': audience_label(m.get('tag'), list_names),
                          'first': rs[0]['created'], 'last': rs[-1]['created'], **s})
    campaigns.sort(key=lambda x: x['last'], reverse=True)
    lists = []
    for lid, rs in by_list.items():
        s = _summarize(rs, replies, clicks, fset)
        if s['attempted']: lists.append({'id': lid, 'name': list_names.get(lid, 'List'), **s})
    lists.sort(key=lambda x: x['attempted'], reverse=True)
    failures = sorted(({'code': v['code'], 'title': v['title'], 'advice': v['advice'], 'count': v['count'], 'campaigns': len(v['campaigns'])} for v in by_reason.values()), key=lambda x: -x['count'])
    # who to follow up with: people who replied or clicked
    people = {}
    for r in rows:
        if r['status'] not in DELIVERED and r['id'] not in clicks: continue
        p = people.setdefault(r['phone'], {'phone': r['phone'], 'contact': r['contact'], 'read': 0, 'replied': 0, 'clicks': 0, 'last': r['created'], 'campaigns': set()})
        p['read'] += r['status'] == 'read'; p['replied'] += r['id'] in replies; p['clicks'] += len(clicks.get(r['id'], ())); p['last'] = max(p['last'], r['created']); p['campaigns'].add(r['campaign'])
    names = {r['id']: r['name'] for r in c.execute('SELECT id,name FROM contacts')}
    engaged = []
    for p in people.values():
        if not (p['replied'] or p['clicks']): continue
        engaged.append({'phone': p['phone'], 'name': names.get(p['contact']) or '', 'read': p['read'], 'replied': p['replied'], 'clicks': p['clicks'], 'last': p['last'], 'campaigns': len(p['campaigns'])})
    engaged.sort(key=lambda x: (-(x['clicks'] * 2 + x['replied'] * 3), x['last']))
    # tracked link table: one row per campaign + address
    tracked, per_link = {}, {}
    for i in range(0, len(links), 500):
        chunk = [l['id'] for l in links[i:i + 500]]; marks = ','.join('?' * len(chunk))
        for k in c.execute(f'SELECT link,COUNT(*) n FROM link_clicks WHERE link IN ({marks}) AND bot=0 GROUP BY link', chunk): per_link[k['link']] = k['n']
    for l in links:
        t = tracked.setdefault((l['campaign'], l['url']), {'campaign': l['campaign'], 'campaign_name': meta.get(l['campaign'], {}).get('name', 'Campaign'), 'url': l['url'], 'label': l['label'] or '', 'sent': 0, 'clicks': 0, 'clickers': 0})
        n = per_link.get(l['id'], 0); t['sent'] += 1; t['clicks'] += n; t['clickers'] += 1 if n else 0
    tracked_list = sorted(tracked.values(), key=lambda x: (-x['clicks'], -x['sent']))
    for t in tracked_list: t['rate'] = _rate(t['clickers'], t['sent'])
    out = {
        'period': {k: per[k] for k in ('key', 'from', 'to', 'days', 'granularity')} | {'prev': ({k: per['prev'][k] for k in ('from', 'to')} if per.get('prev') else None)},
        'filters': {'tests': bool(flt.get('tests')), 'campaign': int(flt['campaign']) if flt.get('campaign') else None, 'list': int(flt['list']) if flt.get('list') else None},
        'first_send': first, 'has_data': bool(rows),
        'kpis': {'cur': cur, 'prev': prev}, 'daily': daily, 'prev_daily': prev_daily, 'heatmap': heat, 'best': best_times(heat),
        'campaigns': campaigns, 'lists': lists, 'failures': failures, 'engaged': engaged[:15],
        'links': {'tracked': tracked_list, 'bot_hits': bots, 'clicks': cur['clicks'], 'clickers': cur['clickers']},
        'audience': audience(c, per, tz),
    }
    buttonclicks.overlay(out, c, per, flt, _bucket, gran, tz)
    ga4.overlay(out, c, per, flt, _bucket, gran, tz)          # Google Analytics, when connected, takes over the click numbers
    spend.overlay(out, c, per, flt, _bucket, gran)             # money spent on messages (Meta's billing figures)
    out['insights'] = insights(out)
    return out


def best_times(heat, minimum=5):
    """The weekdays and hours where people read the most (needs a few messages before it says anything)."""
    att, rd = heat['attempted'], heat['read']
    dl = heat['delivered']
    slots, days = [], []
    for wd in range(7):
        a = sum(att[wd]); d = sum(dl[wd]); r = sum(rd[wd])
        days.append({'day': wd, 'attempted': a, 'rate': _rate(r, d) if d >= minimum else None})
        for hr in range(24):
            if dl[wd][hr] >= minimum: slots.append({'day': wd, 'hour': hr, 'delivered': dl[wd][hr], 'rate': _rate(rd[wd][hr], dl[wd][hr])})
    slots.sort(key=lambda x: (-x['rate'], -x['delivered']))
    return {'slots': slots[:3], 'days': days}


# ---------- one campaign ----------

def campaign_report(c, cid, tz, flt=None):
    camp = c.execute('SELECT * FROM campaigns WHERE id=?', (cid,)).fetchone()
    if not camp: raise ValueError('That campaign no longer exists.')
    camp = dict(camp)
    list_names = {r['id']: r['name'] for r in c.execute('SELECT id,name FROM lists')}
    rows = []
    for r in c.execute('SELECT d.id,d.campaign,d.contact,d.phone,d.status,d.error,d.created,d.run,d.delivered_at,d.read_at FROM deliveries d WHERE d.campaign=? ORDER BY d.created,d.id', (cid,)):
        x = dict(r); x['ts'] = parse_dt(x['created']) or datetime.fromtimestamp(0, timezone.utc); rows.append(x)
    first = rows[0]['created'] if rows else None
    replies = reply_map(c, rows, first or '1970-01-01') if rows else {}
    clicks, bots, links = load_clicks(c, rows)
    s = _summarize(rows, replies, clicks); s['bot_hits'] = bots
    # timeline: hourly while the campaign is young, daily afterwards
    events = {'sent': [], 'read': [], 'replied': [], 'clicks': []}
    for r in rows:
        if r['status'] in ATTEMPTED: events['sent'].append(r['ts'])
        t = parse_dt(r.get('read_at'))
        if t: events['read'].append(t)
        if r['id'] in replies: events['replied'].append(replies[r['id']])
        events['clicks'].extend(clicks.get(r['id'], ()))
    everything = [t for v in events.values() for t in v]
    timeline = {'unit': 'hour', 'points': []}
    if everything:
        lo, hi = min(everything).astimezone(tz), max(everything).astimezone(tz)
        unit = 'hour' if (hi - lo) <= timedelta(days=5) else 'day'
        step = timedelta(hours=1) if unit == 'hour' else timedelta(days=1)
        cut = lambda t: t.replace(minute=0, second=0, microsecond=0) if unit == 'hour' else t.replace(hour=0, minute=0, second=0, microsecond=0)
        t0 = cut(lo); n = int((cut(hi) - t0) / step) + 1
        pts = [{'at': (t0 + step * i).isoformat(), 'sent': 0, 'read': 0, 'replied': 0, 'clicks': 0} for i in range(min(n, 400))]
        for key, ts in events.items():
            for t in ts:
                i = int((cut(t.astimezone(tz)) - t0) / step)
                if 0 <= i < len(pts): pts[i][key] += 1
        timeline = {'unit': unit, 'points': pts}
    reasons = {}
    for r in rows:
        if r['status'] != 'failed': continue
        code, title, advice = failure_info(r['error'])
        e = reasons.setdefault((code, title), {'code': code, 'title': title, 'advice': advice, 'count': 0}); e['count'] += 1
    runs = {}
    for r in rows: runs.setdefault(r['run'] or r['created'], []).append(r)
    run_list = []
    for run, rs in sorted(runs.items()):
        rr = _summarize(rs, replies, clicks); run_list.append({'run': run, 'attempted': rr['attempted'], 'delivered': rr['delivered'], 'read': rr['read'], 'replied': rr['replied'], 'failed': rr['failed'], 'clicks': rr['clicks']})
    link_rows = {}
    for l in links:
        t = link_rows.setdefault(l['url'], {'url': l['url'], 'label': l['label'] or '', 'sent': 0, 'clicks': 0, 'clickers': 0})
        t['sent'] += 1
    counts = {}
    for i in range(0, len(links), 500):
        chunk = [l['id'] for l in links[i:i + 500]]; marks = ','.join('?' * len(chunk))
        for k in c.execute(f'SELECT link,COUNT(*) n FROM link_clicks WHERE link IN ({marks}) AND bot=0 GROUP BY link', chunk): counts[k['link']] = k['n']
    for l in links:
        n = counts.get(l['id'], 0); t = link_rows[l['url']]; t['clicks'] += n; t['clickers'] += 1 if n else 0
    for t in link_rows.values(): t['rate'] = _rate(t['clickers'], t['sent'])
    top = {}
    for r in rows:
        n = len(clicks.get(r['id'], ()))
        if r['id'] in replies or n: top[r['phone']] = {'phone': r['phone'], 'contact': r['contact'], 'replied': r['id'] in replies, 'clicks': n}
    names = {r['id']: r['name'] for r in c.execute('SELECT id,name FROM contacts')}
    responders = sorted(({**v, 'name': names.get(v['contact']) or ''} for v in top.values()), key=lambda x: (-x['clicks'], not x['replied']))[:20]
    mc = buttonclicks.for_campaign(c, camp)
    gc = ga4.for_campaign(c, camp)
    source = 'ga4' if gc['on'] else 'meta' if mc['on'] and camp['template'] else ('own' if links else 'none')
    if source == 'ga4':
        s['clicks'] = gc['clicks'] or 0; s['clickers'] = gc['people'] or 0; s['click_rate'] = _rate(s['clickers'], s['delivered'])
        for p in timeline['points']: p['clicks'] = 0
        if timeline['unit'] == 'day':
            for p in timeline['points']:
                d = gc['days'].get(p['at'][:10])
                if d: p['clicks'] = d['visits']
        else: timeline['clicks_hidden'] = True
        for r in run_list: r['clicks'] = None
        responders = [{**x, 'clicks': None} for x in responders]
    elif source == 'meta':
        s['clicks'] = mc['clicks'] or 0; s['clickers'] = mc['people'] or 0; s['click_rate'] = _rate(s['clickers'], s['delivered'])
        for p in timeline['points']: p['clicks'] = 0
        if timeline['unit'] == 'day':
            for p in timeline['points']:
                d = mc['days'].get(p['at'][:10])
                if d: p['clicks'] = d['url'] or d['unique']
        else: timeline['clicks_hidden'] = True
        for r in run_list: r['clicks'] = None
        responders = [{**x, 'clicks': None} for x in responders]
    return {
        'clicks_source': source, 'meta': mc, 'ga4': gc,
        'campaign': {'id': camp['id'], 'name': camp['name'], 'kind': camp['kind'], 'template': camp['template'] or 'free text', 'status': camp['status'], 'repeat': camp['repeat'] or 'once',
                     'audience': audience_label(camp['tag'], list_names), 'created': camp['created'], 'next_run': camp['next_run'], 'first_send': first, 'last_send': rows[-1]['created'] if rows else None},
        'spend': campaign_spend(c, camp, s),
        'kpis': s, 'timeline': timeline, 'failures': sorted(reasons.values(), key=lambda x: -x['count']), 'runs': run_list[-30:],
        'links': sorted(link_rows.values(), key=lambda x: -x['clicks']), 'responders': responders,
    }


def campaign_spend(c, camp, s):
    """Estimated cost of one campaign: messages delivered x the average price of a paid message over the last 120 days (Meta bills per message, not per campaign)."""
    today = date.today(); sp = spend.period(c, (today - timedelta(days=120)).isoformat(), today.isoformat())
    paid = bool(camp['template']) and camp['template'] != 'free text'
    return {'estimate': 0.0 if not paid else (round(s['delivered'] * sp['avg_paid'], 4) if sp['avg_paid'] is not None else None), 'avg': sp['avg_paid'], 'paid': paid, 'delivered': s['delivered']}


# ---------- the recipients table ----------

def messages_page(c, per, flt, page=1, size=25, q='', status='all', campaign=None):
    extra, args = _where(flt)
    sql = ' FROM deliveries d JOIN campaigns p ON p.id=d.campaign LEFT JOIN contacts ct ON ct.id=d.contact WHERE d.created>=? AND d.created<?' + extra
    args = [per['start'], per['end']] + args
    if campaign: sql += ' AND d.campaign=?'; args.append(int(campaign))
    if status in STATUS_GROUPS:
        marks = ','.join('?' * len(STATUS_GROUPS[status])); sql += f' AND d.status IN ({marks})'; args += list(STATUS_GROUPS[status])
    q = str(q or '').strip()
    if q:
        like = '%' + q.replace('%', '').replace('_', '') + '%'
        sql += ' AND (d.phone LIKE ? OR ct.name LIKE ? OR p.name LIKE ?)'; args += [like, like, like]
    total = c.execute('SELECT COUNT(*)' + sql, args).fetchone()[0]
    size = max(5, min(int(size or 25), 200)); pages = max(1, -(-total // size)); page = max(1, min(int(page or 1), pages))
    got = [dict(r) for r in c.execute('SELECT d.id,d.campaign,d.contact,d.phone,d.status,d.error,d.created,p.name campaign_name,ct.name name' + sql + ' ORDER BY d.created DESC,d.id DESC LIMIT ? OFFSET ?', args + [size, (page - 1) * size])]
    for r in got: r['ts'] = parse_dt(r['created']) or datetime.fromtimestamp(0, timezone.utc)
    replies = reply_map(c, got, per['start']) if got else {}
    clicks = load_clicks(c, got)[0] if got else {}
    out = []
    for r in got:
        code, title, advice = failure_info(r['error']) if r['status'] in ('failed',) else (None, '', '')
        out.append({'id': r['id'], 'name': r['name'] or '', 'phone': r['phone'], 'campaign': r['campaign'], 'campaign_name': r['campaign_name'], 'status': r['status'], 'created': r['created'],
                    'reason': title if r['status'] == 'failed' else (r['error'] or '')[:140], 'replied': r['id'] in replies, 'clicks': len(clicks.get(r['id'], ()))})
    return {'rows': out, 'total': total, 'page': page, 'pages': pages, 'size': size}


def reply_details(c, rows, since_iso):
    """{delivery id: {'at', 'text', 'kind', 'profile'}}: the first message each person wrote back within a week of a delivered message.
    The same rule as reply_map (so the numbers agree), plus what they wrote."""
    if not rows: return {}
    phones = {r['phone'] for r in rows}
    last = max(r['ts'] for r in rows) + REPLY_WINDOW
    got = {}
    for m in c.execute("SELECT phone,created,body,kind,name FROM messages WHERE direction='in' AND created>=? AND created<? ORDER BY created,id", (since_iso, last.isoformat())):
        if m['phone'] not in phones: continue
        t = parse_dt(m['created'])
        if t: got.setdefault(m['phone'], []).append((t, m['body'] or '', m['kind'] or '', m['name'] or ''))
    times = {}
    for ph, v in got.items():
        v.sort(key=lambda x: x[0]); times[ph] = [x[0] for x in v]
    out = {}
    for r in rows:
        if r['status'] not in DELIVERED: continue
        ts = times.get(r['phone'])
        if not ts: continue
        i = bisect.bisect_left(ts, r['ts'])
        if i < len(ts) and ts[i] < r['ts'] + REPLY_WINDOW:
            t, body, kind, profile = got[r['phone']][i]
            out[r['id']] = {'at': t, 'text': body, 'kind': kind, 'profile': profile}
    return out


def _contact_status(unsubscribed, consent):
    return 'opted_out' if unsubscribed else 'opted_in' if consent else 'pending'


def phone_replies(c):
    """{phone: [{'campaign', 'at', 'text'}, ...]} for the Conversations "Replies" tab: the latest reply to each campaign a person answered, newest first."""
    rows = load_rows(c, '', '9999-12-31', {})
    det = reply_details(c, rows, min((r['created'] for r in rows), default=''))
    best = {}
    for r in rows:
        d = det.get(r['id'])
        if not d: continue
        cur = best.setdefault(r['phone'], {}).get(r['campaign'])
        if not cur or d['at'] > cur['_t']: best[r['phone']][r['campaign']] = {'campaign': r['campaign'], 'at': d['at'].isoformat(), 'text': d['text'][:140], '_t': d['at']}
    return {ph: [{k: v for k, v in x.items() if k != '_t'} for x in sorted(m.values(), key=lambda x: x['_t'], reverse=True)] for ph, m in best.items()}


def reply_rows(c, per, flt, campaign=None, q=''):
    """Every reply in the period, newest first: who wrote, their number, which campaign they answered, what they wrote and when."""
    rows = load_rows(c, per['start'], per['end'], flt)
    if campaign: rows = [r for r in rows if r['campaign'] == int(campaign)]
    det = reply_details(c, rows, per['start'])
    if not det: return []
    by_id, by_phone = {}, {}
    for k in c.execute('SELECT id,phone,name,consent,unsubscribed FROM contacts'): by_id[k['id']] = k; by_phone[k['phone']] = k
    out = []
    for r in rows:
        d = det.get(r['id'])
        if not d: continue
        k = by_id.get(r['contact']) or by_phone.get(r['phone'])
        sent = parse_dt(r['delivered_at']) or r['ts']
        out.append({'id': r['id'], 'name': (k and k['name']) or d['profile'] or '', 'phone': r['phone'], 'campaign': r['campaign'], 'campaign_name': r['cname'],
                    'status': r['status'], 'sent_at': r['created'], 'replied_at': d['at'].isoformat(), 'after_minutes': max(0, int((d['at'] - sent).total_seconds() // 60)),
                    'text': d['text'][:500], 'kind': d['kind'], 'contact_status': _contact_status(k['unsubscribed'], k['consent']) if k else 'pending'})
    q = str(q or '').strip().lower()
    if q:
        digits = re.sub(r'\D', '', q)
        out = [x for x in out if q in (x['name'] or '').lower() or q in x['campaign_name'].lower() or q in x['text'].lower() or (digits and digits in re.sub(r'\D', '', x['phone']))]
    out.sort(key=lambda x: (x['replied_at'], x['id']), reverse=True)
    return out


def replies_page(c, per, flt, page=1, size=25, q='', campaign=None):
    allr = reply_rows(c, per, flt, campaign, q)
    size = max(5, min(int(size or 25), 200)); total = len(allr); pages = max(1, -(-total // size)); page = max(1, min(int(page or 1), pages))
    return {'rows': allr[(page - 1) * size: page * size], 'total': total, 'people': len({x['phone'] for x in allr}), 'page': page, 'pages': pages, 'size': size}


def all_rows_for_export(c, per, flt, limit=50000):
    """Every message of the period for the data exports (name, phone, campaign, status, reason, times, reply and click flags)."""
    extra, args = _where(flt)
    sql = ('SELECT d.id,d.campaign,d.contact,d.phone,d.status,d.error,d.created,d.delivered_at,d.read_at,p.name campaign_name,ct.name name '
           'FROM deliveries d JOIN campaigns p ON p.id=d.campaign LEFT JOIN contacts ct ON ct.id=d.contact WHERE d.created>=? AND d.created<?' + extra + ' ORDER BY d.created DESC,d.id DESC LIMIT ?')
    got = []
    for r in c.execute(sql, [per['start'], per['end']] + args + [limit]):
        x = dict(r); x['ts'] = parse_dt(x['created']) or datetime.fromtimestamp(0, timezone.utc); got.append(x)
    replies = reply_map(c, got, per['start']); clicks = load_clicks(c, got)[0]
    out = []
    for r in got:
        _, title, _ = failure_info(r['error']) if r['status'] == 'failed' else (None, '', '')
        out.append({'name': r['name'] or '', 'phone': r['phone'], 'campaign': r['campaign_name'], 'status': r['status'], 'reason': title if r['status'] == 'failed' else (r['error'] or ''),
                    'sent_at': r['created'], 'delivered_at': r['delivered_at'] or '', 'read_at': r['read_at'] or '', 'replied': 'yes' if r['id'] in replies else '', 'clicks': len(clicks.get(r['id'], ()))})
    return out


def unique_failed_rows(rows, one_campaign=False):
    """From all_rows_for_export (newest first): one row per failed number, its newest failed message, leaving out numbers a later attempt reached
    (with one campaign picked, just that campaign's failed numbers)."""
    seen, out = set(), []
    for r in rows:
        if r['status'] not in ATTEMPTED: continue
        ph = norm_phone(r['phone'])
        if one_campaign:
            if r['status'] == 'failed' and ph not in seen: seen.add(ph); out.append(r)
            continue
        if ph in seen: continue
        seen.add(ph)
        if r['status'] == 'failed': out.append(r)
    return out


# ---------- audience and conversations ----------

def audience(c, per, tz):
    """Who is on the list now, how it moved during the period, and how much people wrote back."""
    q = lambda sql, a=(): c.execute(sql, a).fetchone()[0] or 0
    total = q('SELECT COUNT(*) FROM contacts')
    opted_out = q('SELECT COUNT(*) FROM contacts WHERE unsubscribed=1')
    opted_in = q('SELECT COUNT(*) FROM contacts WHERE consent=1 AND unsubscribed=0')
    new = q('SELECT COUNT(*) FROM contacts WHERE created>=? AND created<?', (per['start'], per['end']))
    left = q('SELECT COUNT(*) FROM contacts WHERE unsubscribed=1 AND status_changed>=? AND status_changed<?', (per['start'], per['end']))
    inbound = q("SELECT COUNT(*) FROM messages WHERE direction='in' AND created>=? AND created<?", (per['start'], per['end']))
    talkers = q("SELECT COUNT(DISTINCT phone) FROM messages WHERE direction='in' AND created>=? AND created<?", (per['start'], per['end']))
    d0, d1, gran = date.fromisoformat(per['from']), date.fromisoformat(per['to']), per['granularity']
    series = {b: {'date': b.isoformat(), 'new': 0, 'left': 0, 'inbound': 0} for b in _buckets(d0, d1, gran)}
    def put(sql, key):
        for r in c.execute(sql, (per['start'], per['end'])):
            t = parse_dt(r[0])
            if t and (b := series.get(_bucket(t.astimezone(tz).date(), gran))) is not None: b[key] += 1
    put('SELECT created FROM contacts WHERE created>=? AND created<?', 'new')
    put('SELECT status_changed FROM contacts WHERE unsubscribed=1 AND status_changed>=? AND status_changed<?', 'left')
    put("SELECT created FROM messages WHERE direction='in' AND created>=? AND created<?", 'inbound')
    return {'total': total, 'opted_in': opted_in, 'opted_out': opted_out, 'pending': max(0, total - opted_in - opted_out), 'new': new, 'left': left,
            'inbound': inbound, 'talkers': talkers, 'daily': [series[b] for b in sorted(series)]}


def _pct(x): return f'{round(x * 100)}%'


def insights(rep):
    """A few plain sentences about what stands out. Only says things the numbers support."""
    out, k = [], rep['kpis']['cur']
    if not k['attempted']: return out
    prev = rep['kpis']['prev']
    if prev and prev['attempted'] >= 10 and k['read_rate'] is not None and prev['read_rate'] is not None:
        diff = k['read_rate'] - prev['read_rate']
        if abs(diff) >= 0.05:
            out.append({'tone': 'good' if diff > 0 else 'warn', 'text': f"Read rate is {'up' if diff > 0 else 'down'} {round(abs(diff) * 100)} points on the previous period ({_pct(prev['read_rate'])} → {_pct(k['read_rate'])})."})
    camps = [x for x in rep['campaigns'] if x['delivered'] >= 10 and x['read_rate'] is not None]
    if len(camps) >= 2:
        best = max(camps, key=lambda x: x['read_rate'])
        out.append({'tone': 'good', 'text': f"“{best['name']}” was read the most: {_pct(best['read_rate'])} of delivered messages."})
    if k['failed'] and k['fail_rate'] is not None and k['fail_rate'] >= 0.05 and rep['failures']:
        top = rep['failures'][0]
        out.append({'tone': 'warn', 'text': f"{k['failed']} {'number' if k['failed'] == 1 else 'numbers'} could not be reached ({_pct(k['fail_rate'])} of the numbers tried; a number that failed again in a retry is counted once). Most common reason: {top['title'][0].lower() + top['title'][1:]} ({top['count']})."})
    slots = rep['best']['slots']
    if slots:
        s = slots[0]; names = ['Mondays', 'Tuesdays', 'Wednesdays', 'Thursdays', 'Fridays', 'Saturdays', 'Sundays']
        out.append({'tone': 'info', 'text': f"{names[s['day']]} around {s['hour']:02d}:00 got the highest read rate ({_pct(s['rate'])} of {s['delivered']} delivered)."})
    if k['clicks']:
        out.append({'tone': 'good', 'text': f"{k['clickers']} people opened your links ({k['clicks']} clicks)."})
    if k['replied']:
        out.append({'tone': 'good', 'text': f"{k['replied']} people replied within a week of a message ({_pct(k['reply_rate'])} of delivered)."})
    if k['unclear']:
        out.append({'tone': 'warn', 'text': f"{k['unclear']} messages are marked unclear because the app restarted while sending. Check WhatsApp before resending."})
    left = rep['audience']['left']
    if left:
        out.append({'tone': 'warn', 'text': f"{left} people opted out during this period."})
    return out[:6]
