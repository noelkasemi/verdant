"""Link visits from Google Analytics (GA4).

The links in your messages go straight to your own website, so they keep working when this computer is off. Your website already reports its
visits to Google Analytics; Verdant reads those numbers (read-only, through a Google service account) and shows them per campaign in Reports.

This module has no network code except what is passed in: server.py talks to Google, this module signs the login, reads the answer,
stores it and shapes it for Reports. The RSA signing is done here with plain Python integers, so nothing has to be installed."""
import base64
import hashlib
import json
import re
from datetime import datetime, timezone, timedelta, date
from urllib.parse import urlparse, parse_qsl, urlencode

SCOPE = 'https://www.googleapis.com/auth/analytics.readonly'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
WINDOW_DAYS = 14          # people open a catalogue link for a while after the message arrives
SCHEMA = """CREATE TABLE IF NOT EXISTS ga4_visits(day TEXT NOT NULL,page TEXT NOT NULL,source TEXT NOT NULL,medium TEXT NOT NULL,campaign TEXT NOT NULL,
  sessions INTEGER DEFAULT 0,users INTEGER DEFAULT 0,PRIMARY KEY(day,page,source,medium,campaign));
CREATE TABLE IF NOT EXISTS ga4_templates(name TEXT PRIMARY KEY,urls TEXT);"""


# ---------- Google sign-in (service account, RS256) ----------

def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def read_key(text):
    """The service-account key a person pasted (the JSON file Google gives them). Returns the dict, or raises ValueError saying what is wrong."""
    try: key = json.loads(text) if isinstance(text, str) else dict(text)
    except (ValueError, TypeError): raise ValueError('That is not the key file. Open the .json file Google gave you in Notepad, select everything (Ctrl+A), copy and paste it here.')
    if not isinstance(key, dict) or key.get('type') != 'service_account' or not key.get('client_email') or not key.get('private_key'):
        raise ValueError('That does not look like a Google service-account key (it should contain "type": "service_account", a client_email and a private_key).')
    try: _rsa_parts(key['private_key'])
    except ValueError: raise ValueError('The private key inside that file could not be read. Paste the whole file again, exactly as Google gave it.')
    return {'type': 'service_account', 'client_email': str(key['client_email']).strip(), 'private_key': str(key['private_key']), 'project_id': str(key.get('project_id') or '')}


def _der(data, pos=0):
    """One DER element: (tag, value bytes, next position)."""
    tag = data[pos]; n = data[pos + 1]; pos += 2
    if n & 0x80:
        k = n & 0x7f
        if k == 0 or k > 4: raise ValueError('bad length')
        n = int.from_bytes(data[pos:pos + k], 'big'); pos += k
    if pos + n > len(data): raise ValueError('truncated')
    return tag, data[pos:pos + n], pos + n


def _rsa_parts(pem):
    """(modulus, private exponent) from a PKCS#8 or PKCS#1 PEM private key."""
    try:
        body = re.sub(r'-----[^-]+-----|\s+', '', str(pem))
        der = base64.b64decode(body + '=' * (-len(body) % 4), validate=True)
        tag, seq, _ = _der(der)
        if tag != 0x30: raise ValueError('not a sequence')
        items = []; pos = 0
        while pos < len(seq):
            t, v, pos = _der(seq, pos); items.append((t, v))
        if len(items) >= 3 and items[2][0] == 0x04:              # PKCS#8: version, algorithm, OCTET STRING holding the PKCS#1 key
            tag, seq, _ = _der(items[2][1])
            items = []; pos = 0
            while pos < len(seq):
                t, v, pos = _der(seq, pos); items.append((t, v))
        ints = [int.from_bytes(v, 'big') for t, v in items if t == 0x02]
        if len(ints) < 4: raise ValueError('not an RSA key')
        n, d = ints[1], ints[3]
        if n.bit_length() < 1024 or d <= 1: raise ValueError('key too small')
        return n, d
    except (ValueError, IndexError, TypeError, base64.binascii.Error):
        raise ValueError('bad key')


# DigestInfo prefix for SHA-256 (RFC 8017, section 9.2)
_SHA256_PREFIX = bytes.fromhex('3031300d060960864801650304020105000420')


def rs256(private_key_pem, message):
    n, d = _rsa_parts(private_key_pem)
    size = (n.bit_length() + 7) // 8
    t = _SHA256_PREFIX + hashlib.sha256(message).digest()
    if size < len(t) + 11: raise ValueError('bad key')
    em = b'\x00\x01' + b'\xff' * (size - len(t) - 3) + b'\x00' + t
    return pow(int.from_bytes(em, 'big'), d, n).to_bytes(size, 'big')


def sign_jwt(key, now, scope=SCOPE):
    """The signed request Google exchanges for a short-lived access token."""
    head = _b64(json.dumps({'alg': 'RS256', 'typ': 'JWT'}, separators=(',', ':')).encode())
    claim = _b64(json.dumps({'iss': key['client_email'], 'scope': scope, 'aud': TOKEN_URL, 'iat': int(now), 'exp': int(now) + 3300}, separators=(',', ':')).encode())
    signing = (head + '.' + claim).encode()
    return head + '.' + claim + '.' + _b64(rs256(key['private_key'], signing))


# ---------- the report request and its answer ----------

DIMENSIONS = ['date', 'landingPagePlusQueryString', 'sessionSource', 'sessionMedium', 'sessionCampaignName']
METRICS = ['sessions', 'totalUsers']


def report_body(d0, d1, offset=0, limit=10000):
    return {'dateRanges': [{'startDate': d0, 'endDate': d1}], 'dimensions': [{'name': n} for n in DIMENSIONS], 'metrics': [{'name': n} for n in METRICS],
            'limit': limit, 'offset': offset, 'keepEmptyRows': False}


def _int(v):
    try: return max(0, int(float(v)))
    except (TypeError, ValueError): return 0


def parse(response):
    """Rows from one Google answer: [{'day','page','source','medium','campaign','sessions','users'}]."""
    out = []
    for r in (response or {}).get('rows') or []:
        dims = [x.get('value', '') for x in r.get('dimensionValues') or []]; vals = [x.get('value', '0') for x in r.get('metricValues') or []]
        if len(dims) < 5 or len(vals) < 2: continue
        raw = dims[0]
        if not re.fullmatch(r'\d{8}', raw): continue
        out.append({'day': f'{raw[:4]}-{raw[4:6]}-{raw[6:]}', 'page': page_key(dims[1]) or '/', 'source': (dims[2] or '(direct)')[:80], 'medium': (dims[3] or '(none)')[:80],
                    'campaign': (dims[4] or '(not set)')[:80], 'sessions': _int(vals[0]), 'users': _int(vals[1])})
    return out


def save(c, rows):
    """Store rows. Google may still be adding to the last day or two, so the newest answer replaces the old one for that day."""
    merged = {}
    for r in rows:                                   # two Google rows can normalise to the same page: add them up
        k = (r['day'], r['page'], r['source'], r['medium'], r['campaign'])
        e = merged.setdefault(k, [0, 0]); e[0] += r['sessions']; e[1] += r['users']
    for k, (s, u) in merged.items():
        c.execute('INSERT OR REPLACE INTO ga4_visits(day,page,source,medium,campaign,sessions,users) VALUES(?,?,?,?,?,?,?)', (*k, s, u))
    return len(merged)


# ---------- which page is which ----------

_IGNORED = re.compile(r'^(utm_.*|fbclid|gclid|gbraid|wbraid|igshid|ref|_ga|_gl|mc_.*|msclkid)$', re.I)


def page_key(url):
    """A web address (or the path Google reports) reduced to what identifies the page: the path plus its meaningful query parameters.
    https://shop.example/preview.html?catalog=black-friday&utm_source=x  ->  /preview.html?catalog=black-friday"""
    s = str(url or '').strip()
    if not s: return ''
    try: u = urlparse(s if re.match(r'^[a-z][a-z0-9+.-]*://', s, re.I) else 'http://x' + (s if s.startswith('/') else '/' + s))
    except ValueError: return ''
    path = re.sub(r'/{2,}', '/', u.path or '/')
    if len(path) > 1: path = path.rstrip('/')
    q = sorted((k.lower(), v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not _IGNORED.match(k))
    return (path + ('?' + urlencode(q) if q else ''))[:240]


def page_matches(campaign_key, visited_key):
    """A campaign's link matches a visited page when they are the same page; a link without parameters also covers the same path with any."""
    if campaign_key == visited_key: return True
    return '?' not in campaign_key and visited_key.split('?', 1)[0] == campaign_key


def urls_in(text):
    return [u.rstrip('.,;:!?)»”"\'') for u in re.findall(r'https?://[^\s<>"\']+', str(text or ''))]


def template_urls(components):
    """The web addresses a template's buttons open (a trailing {{1}} is kept so campaigns can fill it in)."""
    out = []
    for comp in components or []:
        if str(comp.get('type', '')).upper() != 'BUTTONS': continue
        for i, b in enumerate(comp.get('buttons') or []):
            if str(b.get('type', '')).upper() == 'URL' and b.get('url'): out.append({'index': i, 'url': str(b['url'])})
    return out


def store_templates(c, templates):
    """Remember each template's button addresses (for campaigns saved without the template's details)."""
    n = 0
    for t in templates:
        if not t.get('name'): continue
        c.execute('INSERT OR REPLACE INTO ga4_templates(name,urls) VALUES(?,?)', (t['name'], json.dumps(template_urls(t.get('components')))))
        n += 1
    return n


def campaign_pages(c, only=None):
    """{campaign id: {page keys the campaign's messages link to}}, worked out from what Verdant saved with each campaign."""
    cached = {r['name']: r['urls'] for r in c.execute('SELECT name,urls FROM ga4_templates')}
    q = 'SELECT id,template,body,params FROM campaigns' + (' WHERE id=?' if only else '')
    out = {}
    for r in c.execute(q, (only,) if only else ()):
        keys = set(); params = {}; urls = []
        try: params = json.loads(r['params']) if r['params'] else {}
        except ValueError: params = {}
        values = params.get('values') or {}
        buttons = template_urls(params.get('components'))
        if not buttons and r['template']:
            try: buttons = json.loads(cached.get(r['template']) or '[]')
            except ValueError: buttons = []
        given = values.get('urls') or {}
        for b in buttons:
            u = b['url']
            if '{{' in u:
                suffix = str(given.get(str(b['index'])) or '').strip()
                if not suffix: continue
                u = u.split('{{')[0] + suffix
            urls.append(u)
        urls += urls_in(r['body'])
        for v in values.get('body') or []: urls += urls_in(v)
        for u in urls:
            k = page_key(u)
            if k: keys.add(k)
        if keys: out[r['id']] = keys
    return out


def from_whatsapp(source, medium, campaign=''):
    """Visits that plausibly came from a WhatsApp message: people arriving directly (a link tapped in WhatsApp has no referrer) or tagged as WhatsApp."""
    s = (source or '').strip().lower()
    if s in ('', '(direct)', '(not set)'): return True
    blob = ' '.join((s, (medium or '').lower(), (campaign or '').lower()))
    return any(w in blob for w in ('whatsapp', 'wa.me', 'wl.co'))


# ---------- reading it back ----------

def settings(c):
    return dict(c.execute('SELECT key,value FROM settings').fetchall())


def is_on(c):
    s = settings(c)
    return s.get('ga4_on') == 'yes' and bool(s.get('ga4_property'))


def status(c):
    s = settings(c)
    return {'on': is_on(c), 'property': s.get('ga4_property', ''), 'since': s.get('ga4_since', ''), 'last_sync': s.get('ga4_sync', ''), 'error': s.get('ga4_error', '')}


def _load(c, d0, d1, only_pages=None):
    out = []
    for r in c.execute('SELECT * FROM ga4_visits WHERE day>=? AND day<=? ORDER BY day', (d0, d1)):
        x = dict(r)
        x['wa'] = from_whatsapp(x['source'], x['medium'], x['campaign'])
        out.append(x)
    return out


def _totals(rows):
    t = {'visits': 0, 'people': 0, 'other': 0}
    for r in rows:
        if r['wa']: t['visits'] += r['sessions']; t['people'] += r['users']
        else: t['other'] += r['sessions']
    return t


def _rate(a, b): return (a / b) if b else None


def by_page(rows, pages_of, names):
    g = {}
    for r in rows:
        if not r['wa']: continue
        e = g.setdefault(r['page'], {'page': r['page'], 'visits': 0, 'people': 0, 'campaigns': []})
        e['visits'] += r['sessions']; e['people'] += r['users']
    for e in g.values():
        e['campaigns'] = sorted(names.get(cid, '') for cid, keys in pages_of.items() if any(page_matches(k, e['page']) for k in keys))
        e['campaigns'] = [x for x in e['campaigns'] if x]
    return sorted(g.values(), key=lambda x: -x['visits'])


def by_source(rows):
    g = {}
    for r in rows:
        e = g.setdefault((r['source'], r['medium']), {'source': r['source'], 'medium': r['medium'], 'visits': 0, 'people': 0, 'counted': r['wa']})
        e['visits'] += r['sessions']; e['people'] += r['users']
    return sorted(g.values(), key=lambda x: -x['visits'])


def _by_day(rows):
    g = {}
    for r in rows: g.setdefault(r['day'], []).append(r)
    return sorted(g.items())


def attribute(c, rows, pages_of=None):
    """Which campaign each day of visits to a page belongs to: the campaign linking to that page that sent most recently (within two weeks).
    {campaign id: {day: {'visits','people','shared'}}}. 'shared' = another campaign linked to the same page in that window, so the split is an estimate."""
    pages_of = pages_of if pages_of is not None else campaign_pages(c)
    rows = [r for r in rows if r['wa']]
    if not rows or not pages_of: return {}
    sends = {}
    for r in c.execute("SELECT d.campaign cid,substr(d.created,1,10) day,COUNT(*) n FROM deliveries d WHERE d.status<>'cancelled' GROUP BY d.campaign,substr(d.created,1,10)"):
        if r['cid'] in pages_of: sends.setdefault(r['cid'], []).append((r['day'], r['n']))
    out = {}
    for (day, page), grp in _group(rows).items():
        d = date.fromisoformat(day); lo = (d - timedelta(days=WINDOW_DAYS)).isoformat()
        cand = []                                                # (last send day, campaign, sends that day)
        for cid, keys in pages_of.items():
            if not any(page_matches(k, page) for k in keys): continue
            recent = [(sd, n) for sd, n in sends.get(cid, []) if lo <= sd <= day]
            if recent:
                last = max(sd for sd, _ in recent); cand.append((last, cid, sum(n for sd, n in recent if sd == last)))
        if not cand: continue
        last = max(x[0] for x in cand); latest = [x for x in cand if x[0] == last]
        shared = len(cand) > 1; total = sum(x[2] for x in latest) or 1
        for _, cid, n in latest:
            slot = out.setdefault(cid, {}).setdefault(day, {'visits': 0, 'people': 0, 'shared': False})
            slot['visits'] += round(grp['visits'] * n / total); slot['people'] += round(grp['people'] * n / total); slot['shared'] = slot['shared'] or shared
    return out


def _group(rows):
    g = {}
    for r in rows:
        e = g.setdefault((r['day'], r['page']), {'visits': 0, 'people': 0}); e['visits'] += r['sessions']; e['people'] += r['users']
    return g


def _sum_attr(days):
    return {'clicks': sum(v['visits'] for v in days.values()), 'people': sum(v['people'] for v in days.values()), 'shared': any(v['shared'] for v in days.values())}


def overlay(rep, c, per, flt, bucket, gran, tz):
    """Put Google Analytics' visits into a finished report in place of click numbers. Returns True when it did (rep['clicks_source'] is then 'ga4')."""
    st = status(c); s = settings(c)
    g = {'on': st['on'], 'configured': bool(st['property']), 'property': st['property'], 'since': st['since'], 'last_sync': st['last_sync'], 'error': st['error'], 'scope': 'all',
         'totals': None, 'prev': None, 'days': [], 'pages': [], 'sources': [], 'note': ''}
    rep['links']['ga4'] = g
    if not st['on']: return False
    pages_of = campaign_pages(c); names = {r['id']: r['name'] for r in c.execute('SELECT id,name FROM campaigns')}
    only = None
    if flt.get('campaign'):
        only = int(flt['campaign']); g['scope'] = 'campaign'
        pages_of_sel = {k: v for k, v in pages_of.items() if k == only}
    else:
        pages_of_sel = pages_of
        if flt.get('list'): g['scope'] = 'list'; g['note'] = "Google Analytics counts visits to each page, not to each list, so these numbers cover everyone."

    def pick(rows):
        # Only pages some campaign links to: the website also gets visits to other catalogues and its home page, which are not "link visits" of these messages.
        keys = pages_of_sel.get(only, set()) if only is not None else set().union(*pages_of_sel.values())
        return [r for r in rows if any(page_matches(k, r['page']) for k in keys)]
    rows = pick(_load(c, per['from'], per['to']))
    cur = _totals(rows); g['totals'] = cur
    g['days'] = [{'date': d, 'visits': sum(r['sessions'] for r in grp if r['wa']), 'people': sum(r['users'] for r in grp if r['wa'])} for d, grp in _by_day(rows)]
    g['pages'] = by_page(rows, pages_of, names); g['sources'] = by_source(rows)
    if only is not None and not pages_of_sel.get(only): g['note'] = "Verdant could not find a web address in this campaign's message, so there is nothing to match visits to."
    pr = None
    if per.get('prev'):
        pr = _totals(pick(_load(c, per['prev']['from'], per['prev']['to']))); g['prev'] = pr
    k = rep['kpis']['cur']
    k['clicks'] = cur['visits']; k['clickers'] = cur['people']; k['click_rate'] = _rate(cur['people'], k['delivered'])
    if rep['kpis']['prev'] is not None and pr is not None:
        p = rep['kpis']['prev']; p['clicks'] = pr['visits']; p['clickers'] = pr['people']; p['click_rate'] = _rate(pr['people'], p['delivered'])
    by_bucket = {b['date']: b for b in rep['daily']}
    for b in rep['daily']: b['clicks'] = 0
    for r in rows:
        if not r['wa']: continue
        b = by_bucket.get(bucket(date.fromisoformat(r['day']), gran).isoformat())
        if b is not None: b['clicks'] += r['sessions']
    if rep['prev_daily'] and per.get('prev'):
        p0 = date.fromisoformat(per['prev']['from']); step = 7 if gran == 'week' else 1; start = bucket(p0, gran)
        for b in rep['prev_daily']: b['clicks'] = 0
        for r in pick(_load(c, per['prev']['from'], per['prev']['to'])):
            if not r['wa']: continue
            i = (bucket(date.fromisoformat(r['day']), gran) - start).days // step
            if 0 <= i < len(rep['prev_daily']): rep['prev_daily'][i]['clicks'] += r['sessions']
    attr = attribute(c, rows, pages_of)
    for camp in rep['campaigns']:
        a = _sum_attr(attr.get(camp['id'], {}))
        camp['clicks'] = a['clicks']; camp['clickers'] = a['people']; camp['click_rate'] = _rate(a['people'], camp['delivered']); camp['clicks_shared'] = a['shared']
    for lst in rep['lists']: lst['clicks'] = None; lst['clickers'] = None; lst['click_rate'] = None
    for e in rep['engaged']: e['clicks'] = None
    rep['links']['clicks'] = cur['visits']; rep['links']['clickers'] = cur['people']
    rep['clicks_source'] = 'ga4'
    return True


def for_campaign(c, camp):
    """Visits for one campaign (an estimate when other campaigns linked to the same page that fortnight)."""
    st = status(c)
    out = {'on': st['on'], 'clicks': None, 'people': None, 'shared': False, 'days': {}, 'pages': [], 'found': False}
    if not st['on']: return out
    pages_of = campaign_pages(c)
    mine = pages_of.get(camp['id'], set())
    out['found'] = bool(mine); out['pages'] = sorted(mine)
    rows = [r for r in _load(c, '0000-01-01', '9999-12-31') if any(page_matches(k, r['page']) for k in mine)]
    attr = attribute(c, rows, pages_of).get(camp['id'], {})
    a = _sum_attr(attr)
    out.update({'clicks': a['clicks'], 'people': a['people'], 'shared': a['shared'], 'days': attr})
    return out
