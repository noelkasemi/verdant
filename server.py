"""Verdant: a single-owner, local WhatsApp campaign manager."""
import base64, calendar, unicodedata, csv, hashlib, hmac, io, json, os, re, secrets, sqlite3, threading, time
import urllib.request, urllib.parse, urllib.error
import ipaddress, socket
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from openpyxl import load_workbook
import tpl
import reports
import reports_export
import buttonclicks
import limit
import ga4
import spend

ROOT = Path(os.environ.get('VERDANT_ROOT') or Path(__file__).resolve().parent)   # the installed app points this at its resources folder
DATA = Path(os.environ.get('VERDANT_DATA', str(ROOT / 'data')))
DATA.mkdir(exist_ok=True, parents=True)
DB = DATA / 'verdant.db'
MEDIA = DATA / 'media'
LOCK = threading.RLock()
CTX = threading.local()   # which sender's database this thread is working on (None = the first, main one)
TZ = ZoneInfo('Europe/Tirane')
def set_timezone(name):
    global TZ
    TZ = ZoneInfo(name)
SESSIONS = set()
PORT = int(os.environ.get('PORT', '8787'))
DEFAULT_API_VERSION = 'v25.0'
_last_logged = {}

def log(message, key=None, every=60):
    """Print a timestamped line to the server window. Never pass tokens, secrets or message text.
    With key set, an identical repeating message is printed at most once per `every` seconds."""
    if key is not None:
        text, when = _last_logged.get(key, (None, 0))
        if text == message and time.time() - when < every: return
        _last_logged[key] = (message, time.time())
    print(datetime.now(TZ).strftime('%H:%M:%S'), message, flush=True)

_failed_logins = []

def login_blocked(limit=8, window=600):
    """True after `limit` wrong passwords within `window` seconds; every login waits until the window passes."""
    now = time.time()
    _failed_logins[:] = [t for t in _failed_logins if now - t < window]
    return len(_failed_logins) >= limit

def mask(phone):
    phone = str(phone or '')
    return ('...' + phone[-4:]) if len(phone) > 4 else '...'

class Connection(sqlite3.Connection):
    def __exit__(self, *args):
        try: return super().__exit__(*args)
        finally: self.close()

def current_db():
    return getattr(CTX, 'db', None) or DB

class use_db:
    """Run a block against another sender's database (None = the main one)."""
    def __init__(self, path): self.path = path
    def __enter__(self): self.prev = getattr(CTX, 'db', None); CTX.db = self.path
    def __exit__(self, *a): CTX.db = self.prev

def connect():
    c = sqlite3.connect(current_db(), timeout=30, factory=Connection)
    c.row_factory = sqlite3.Row
    return c

def init():
    with connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY,name TEXT,phone TEXT UNIQUE,tag TEXT,consent INTEGER,unsubscribed INTEGER DEFAULT 0,created TEXT);
        CREATE TABLE IF NOT EXISTS campaigns(id INTEGER PRIMARY KEY,name TEXT,kind TEXT,body TEXT,template TEXT,language TEXT,tag TEXT,repeat TEXT,next_run TEXT,status TEXT,created TEXT);
        CREATE TABLE IF NOT EXISTS deliveries(id INTEGER PRIMARY KEY,campaign INTEGER,run TEXT,contact INTEGER,phone TEXT,status TEXT,message_id TEXT,error TEXT,created TEXT,UNIQUE(campaign,run,contact));
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,wa_id TEXT UNIQUE,phone TEXT,name TEXT,direction TEXT,kind TEXT,body TEXT,status TEXT,error TEXT,created TEXT,seen INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS messages_phone ON messages(phone,created);
        CREATE TABLE IF NOT EXISTS lists(id INTEGER PRIMARY KEY,name TEXT NOT NULL,created TEXT);
        CREATE TABLE IF NOT EXISTS list_members(list_id INTEGER NOT NULL,contact_id INTEGER NOT NULL,PRIMARY KEY(list_id,contact_id));
        CREATE INDEX IF NOT EXISTS list_members_contact ON list_members(contact_id);
        CREATE TABLE IF NOT EXISTS deleted_contacts(phone TEXT PRIMARY KEY,at TEXT);
        CREATE TABLE IF NOT EXISTS import_runs(id INTEGER PRIMARY KEY,at TEXT,filename TEXT,list_name TEXT,total INTEGER,imported INTEGER,updated INTEGER,skipped INTEGER,duplicates INTEGER,issues INTEGER,lists TEXT);
        CREATE TABLE IF NOT EXISTS import_rows(run INTEGER NOT NULL,row INTEGER,kind TEXT,phone TEXT,name TEXT,lists TEXT,reason TEXT,detail TEXT);
        CREATE INDEX IF NOT EXISTS import_rows_run ON import_rows(run,kind,row);
        CREATE TABLE IF NOT EXISTS catalog_items(retailer_id TEXT PRIMARY KEY,name TEXT,price TEXT,image TEXT,availability TEXT,visibility TEXT,pos INTEGER);
        CREATE TABLE IF NOT EXISTS product_lists(id INTEGER PRIMARY KEY,name TEXT NOT NULL,thumb TEXT,items TEXT,created TEXT);
        ''')
        c.execute('CREATE TABLE IF NOT EXISTS media_cache(media TEXT PRIMARY KEY,meta_id TEXT,at REAL)')
        c.execute('CREATE TABLE IF NOT EXISTS alive(id INTEGER PRIMARY KEY CHECK(id=1),at TEXT)')
        # Counted links: one short code per recipient and address, and every time someone opens it.
        c.executescript('''
        CREATE TABLE IF NOT EXISTS links(id INTEGER PRIMARY KEY,code TEXT UNIQUE NOT NULL,delivery INTEGER,campaign INTEGER,contact INTEGER,phone TEXT,url TEXT NOT NULL,label TEXT,created TEXT);
        CREATE INDEX IF NOT EXISTS links_delivery ON links(delivery);
        '''+buttonclicks.SCHEMA+ga4.SCHEMA+spend.SCHEMA+'''
        CREATE INDEX IF NOT EXISTS links_campaign ON links(campaign);
        CREATE TABLE IF NOT EXISTS link_clicks(id INTEGER PRIMARY KEY,link INTEGER NOT NULL,at TEXT NOT NULL,bot INTEGER DEFAULT 0,agent TEXT);
        CREATE INDEX IF NOT EXISTS link_clicks_link ON link_clicks(link,at);
        CREATE INDEX IF NOT EXISTS deliveries_created ON deliveries(created);
        CREATE INDEX IF NOT EXISTS deliveries_campaign ON deliveries(campaign);
        ''')
        for col in ('delivered_at','read_at'):
            if col not in {r[1] for r in c.execute('PRAGMA table_info(deliveries)')}: c.execute(f'ALTER TABLE deliveries ADD COLUMN {col} TEXT')
        if 'track' not in {r[1] for r in c.execute('PRAGMA table_info(campaigns)')}: c.execute('ALTER TABLE campaigns ADD COLUMN track INTEGER DEFAULT 0')
        if 'params' not in {r[1] for r in c.execute('PRAGMA table_info(campaigns)')}: c.execute('ALTER TABLE campaigns ADD COLUMN params TEXT')
        cols={r[1] for r in c.execute('PRAGMA table_info(contacts)')}
        for col in ('source','status_changed'):
            if col not in cols: c.execute(f'ALTER TABLE contacts ADD COLUMN {col} TEXT')
        # Everyone who has written to us is a contact, so consent status is tracked in one place.
        for r in c.execute("SELECT phone,MAX(name) name FROM messages WHERE direction='in' GROUP BY phone").fetchall():
            if not c.execute('SELECT 1 FROM contacts WHERE phone=?',(r['phone'],)).fetchone() and not c.execute('SELECT 1 FROM deleted_contacts WHERE phone=?',(r['phone'],)).fetchone():
                last=c.execute("SELECT body FROM messages WHERE phone=? AND direction='in' ORDER BY created DESC,id DESC LIMIT 1",(r['phone'],)).fetchone()
                c.execute("INSERT INTO contacts(name,phone,tag,consent,unsubscribed,created,source,status_changed) VALUES(?,?,'Inbound',0,?,?,'inbound',?)",(r['name'] or '',r['phone'],1 if is_opt_out(last['body']) else 0,now(),now()))
        # One time only: each group name from earlier imports becomes a list, so nothing set up before is lost.
        if not c.execute("SELECT 1 FROM settings WHERE key='lists_seeded'").fetchone():
            known={}
            for r in c.execute("SELECT id,tag FROM contacts WHERE TRIM(COALESCE(tag,''))!='' AND tag!='Inbound' ORDER BY id").fetchall():
                name=clean_list_name(r['tag']); key=_plain(name)
                if not key: continue
                if key not in known: known[key]=c.execute('INSERT INTO lists(name,created) VALUES(?,?)',(name,now())).lastrowid
                c.execute('INSERT OR IGNORE INTO list_members(list_id,contact_id) VALUES(?,?)',(known[key],r['id']))
            c.execute("INSERT OR REPLACE INTO settings VALUES('lists_seeded','yes')")
        # Never retry a request whose outcome became uncertain after a restart.
        c.execute("UPDATE deliveries SET status='uncertain',error='App restarted during send. Check WhatsApp before retrying.' WHERE status='sending'")
        c.execute("UPDATE messages SET status='uncertain',error='App restarted during send. Check WhatsApp before resending.' WHERE status='sending'")

SHARED_KEYS = ('default_country', 'intl_numbers', 'token', 'app_secret', 'verify_token', 'version', 'app_id', 'public_base', 'ga4_key')

def get_settings():
    with connect() as c: s = dict(c.execute('SELECT key,value FROM settings').fetchall())
    if current_db() != DB:
        # Extra sending numbers share the access token and webhook secrets of the main one.
        with use_db(None): base = get_settings()
        for k in SHARED_KEYS:
            if not s.get(k) and base.get(k): s[k] = base[k]
    return s

def registry():
    with use_db(None):
        try: return json.loads(get_settings().get('senders') or '[]')
        except ValueError: return []

def sender_path(sender_id):
    """Database file for a sender id. Unknown or empty ids mean the main sender."""
    if sender_id and sender_id != 'main' and any(r['id'] == sender_id for r in registry()):
        return DB.parent / f'sender-{sender_id}.db'
    return None

def sender_for_phone_id(phone_id):
    """(database path, name) of the sender that owns this Meta phone number id."""
    if not phone_id: return None, ''
    with use_db(None):
        if get_settings().get('phone_id') == str(phone_id): return None, ''
    for r in registry():
        path = DB.parent / f'sender-{r["id"]}.db'
        with use_db(path):
            if get_settings().get('phone_id') == str(phone_id): return path, r['name']
    return None, ''

def all_paths(): return [None] + [DB.parent / f'sender-{r["id"]}.db' for r in registry()]

def webhook_values(key):
    """Every distinct saved value of a webhook secret: the first number's, plus any a number keeps for its own Meta app."""
    out = []
    for p in all_paths():
        with use_db(p): v = get_settings().get(key, '')
        if v and v not in out: out.append(v)
    return out

def senders_overview():
    out = []
    for r in [{'id': 'main', 'name': None}] + registry():
        with use_db(sender_path(r['id'])):
            s = get_settings()
            out.append({'id': r['id'], 'name': r['name'] or s.get('business_name') or 'Main', 'phone': s.get('display_phone', ''), 'phone_id': s.get('phone_id', ''), 'waba': s.get('waba', ''), 'verified': s.get('verified') == 'yes', 'unread': unread_count()})
    return out

def init_all():
    init()
    with use_db(None):
        try: set_timezone(get_settings().get('timezone') or 'Europe/Tirane')
        except Exception: pass
    for r in registry():
        with use_db(DB.parent / f'sender-{r["id"]}.db'): init()

def settings_save(values):
    with connect() as c:
        c.executemany('INSERT OR REPLACE INTO settings VALUES(?,?)', [(k,str(v)) for k,v in values.items()])

def now(): return datetime.now(timezone.utc).isoformat()

# (name, calling code, trunk prefix dropped from local numbers). Used only when "Accept numbers from other countries" is on.
COUNTRIES = {k: tuple(v.split('|')) for k, v in {
 'AL':'Albania|355|0','AR':'Argentina|54|0','AM':'Armenia|374|0','AU':'Australia|61|0','AT':'Austria|43|0','BD':'Bangladesh|880|0','BY':'Belarus|375|8','BE':'Belgium|32|0',
 'BA':'Bosnia and Herzegovina|387|0','BR':'Brazil|55|0','BG':'Bulgaria|359|0','CA':'Canada|1|','CL':'Chile|56|','CN':'China|86|0','CO':'Colombia|57|','HR':'Croatia|385|0',
 'CY':'Cyprus|357|','CZ':'Czechia|420|','DK':'Denmark|45|','EG':'Egypt|20|0','EE':'Estonia|372|','FI':'Finland|358|0','FR':'France|33|0','GE':'Georgia|995|0','DE':'Germany|49|0',
 'GR':'Greece|30|','HU':'Hungary|36|06','IS':'Iceland|354|','IN':'India|91|0','ID':'Indonesia|62|0','IE':'Ireland|353|0','IL':'Israel|972|0','IT':'Italy|39|','JP':'Japan|81|0',
 'KE':'Kenya|254|0','XK':'Kosovo|383|0','KW':'Kuwait|965|','LV':'Latvia|371|','LT':'Lithuania|370|8','LU':'Luxembourg|352|','MY':'Malaysia|60|0','MT':'Malta|356|','MX':'Mexico|52|',
 'MD':'Moldova|373|0','ME':'Montenegro|382|0','MA':'Morocco|212|0','NL':'Netherlands|31|0','NZ':'New Zealand|64|0','NG':'Nigeria|234|0','MK':'North Macedonia|389|0','NO':'Norway|47|',
 'PK':'Pakistan|92|0','PE':'Peru|51|','PH':'Philippines|63|0','PL':'Poland|48|','PT':'Portugal|351|','QA':'Qatar|974|','RO':'Romania|40|0','RU':'Russia|7|8','SA':'Saudi Arabia|966|0',
 'RS':'Serbia|381|0','SG':'Singapore|65|','SK':'Slovakia|421|0','SI':'Slovenia|386|0','ZA':'South Africa|27|0','KR':'South Korea|82|0','ES':'Spain|34|','SE':'Sweden|46|0',
 'AZ':'Azerbaijan|994|0','KZ':'Kazakhstan|7|8','UZ':'Uzbekistan|998|8','NP':'Nepal|977|0','LK':'Sri Lanka|94|0','TW':'Taiwan|886|0','HK':'Hong Kong|852|','MO':'Macao|853|',
 'KH':'Cambodia|855|0','JO':'Jordan|962|0','LB':'Lebanon|961|0','IQ':'Iraq|964|0','IR':'Iran|98|0','OM':'Oman|968|','BH':'Bahrain|973|','TN':'Tunisia|216|','DZ':'Algeria|213|0','LY':'Libya|218|0',
 'GH':'Ghana|233|0','SN':'Senegal|221|','CI':'Ivory Coast|225|','CM':'Cameroon|237|','ET':'Ethiopia|251|0','TZ':'Tanzania|255|0','UG':'Uganda|256|0','ZM':'Zambia|260|0','ZW':'Zimbabwe|263|0',
 'AO':'Angola|244|','MZ':'Mozambique|258|','EC':'Ecuador|593|0','VE':'Venezuela|58|0','UY':'Uruguay|598|0','PY':'Paraguay|595|0','BO':'Bolivia|591|0','CR':'Costa Rica|506|','PA':'Panama|507|',
 'GT':'Guatemala|502|','DO':'Dominican Republic|1|','JM':'Jamaica|1|','LI':'Liechtenstein|423|','MC':'Monaco|377|','AD':'Andorra|376|','SM':'San Marino|378|','MU':'Mauritius|230|','SY':'Syria|963|0',
 'AF':'Afghanistan|93|0','MM':'Myanmar|95|0','LA':'Laos|856|0','MN':'Mongolia|976|0','KG':'Kyrgyzstan|996|0','TJ':'Tajikistan|992|8','TM':'Turkmenistan|993|8','RW':'Rwanda|250|','SD':'Sudan|249|0',
 'CH':'Switzerland|41|0','TH':'Thailand|66|0','TR':'Turkey|90|0','UA':'Ukraine|380|0','AE':'United Arab Emirates|971|0','GB':'United Kingdom|44|0','US':'United States|1|','VN':'Vietnam|84|0',
}.items()}
def _codes():
    one, two, three = {'1','7'}, set(), set()
    two |= {str(n) for n in (20,27,30,31,32,33,34,36,39,40,41,43,44,45,46,47,48,49,51,52,53,54,55,56,57,58,60,61,62,63,64,65,66,81,82,84,86,90,91,92,93,94,95,98)}
    for a,b in ((211,213),(216,216),(218,218),(220,258),(260,269),(290,291),(297,299),(350,359),(370,383),(385,389),(420,421),(423,423),(500,509),(590,599),(670,670),(672,683),(685,692),(850,850),(852,853),(855,856),(880,880),(886,886),(960,968),(970,977),(992,996),(998,998)):
        three |= {str(n) for n in range(a,b+1)}
    return one, two, three
_CC1, _CC2, _CC3 = _codes()
def valid_calling_code(digits):
    """True when the digits begin with a real country calling code (ITU list). +1 and +7 numbers are always 11 digits."""
    if digits[:1] in _CC1: return len(digits) == 11
    return digits[:2] in _CC2 or digits[:3] in _CC3

ALBANIAN = re.compile(r'\+355[2-9]\d{7,8}')

def phone_rules(s=None):
    """None = the original Albanian-only behaviour (the default). Otherwise (calling code, trunk prefix, ISO) of the chosen default country."""
    s = s if s is not None else get_settings()
    if s.get('intl_numbers') != 'yes': return None
    iso = s.get('default_country') if s.get('default_country') in COUNTRIES else 'AL'
    return (COUNTRIES[iso][1], COUNTRIES[iso][2], iso)

_AUTO = object()
def normalize_phone(value, rules=_AUTO):
    """Return the number as +E.164. `rules` comes from phone_rules(); pass None for the original Albanian-only rules."""
    if rules is _AUTO: rules = phone_rules()
    p = re.sub(r'[\s().-]', '', str(value or '').strip().lstrip("'"))
    if p.startswith('00'): p = '+' + p[2:]
    if rules is None or rules[2] == 'AL':
        if p.startswith('0'): p = '+355' + p[1:]
        elif p.startswith('355'): p = '+' + p
        elif p.startswith(('6','4')) and len(p) in (8,9): p = '+355' + p
    elif not p.startswith('+') and p.isdigit():
        cc, trunk, _ = rules
        if trunk and p.startswith(trunk): p = '+' + cc + p[len(trunk):]
        elif p.startswith(cc) and len(p) >= 11: p = '+' + p  # shortcut: a long bare number that begins with the country code is taken as already complete; 10-digit ones (some Italian mobiles start 39) get the code added
        else: p = '+' + cc + p
    if rules is None:
        if not ALBANIAN.fullmatch(p): raise ValueError('Use a valid Albanian +355 phone number.')
    elif p.startswith('+355'):
        if not ALBANIAN.fullmatch(p): raise ValueError('That is not a valid Albanian +355 phone number.')
    elif not (re.fullmatch(r'\+[1-9]\d{7,14}', p) and valid_calling_code(p[1:])): raise ValueError('Use a valid phone number with country code, for example +39 312 345 6789.')
    return p

def parse_import(payload):
    raw = base64.b64decode(payload['data'], validate=True)
    if len(raw)>5_000_000: raise ValueError('Maximum file size is 5 MB.')
    if payload['filename'].lower().endswith('.xlsx'):
        import zipfile
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > 30_000_000: raise ValueError('Workbook is too large when expanded.')
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        rows = iter(book.active.values)
        headers = [str(x or '').strip().lower() for x in next(rows, [])]
        records = [dict(zip(headers,row)) for _,row in zip(range(10001),rows)]
        book.close()
    elif payload['filename'].lower().endswith('.csv'):
        text = raw.decode('utf-8-sig')
        try: dialect = csv.Sniffer().sniff(text[:4096], delimiters=',;\t')
        except csv.Error: dialect = csv.excel
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
        records = [{str(k).strip().lower():v for k,v in r.items() if k} for r in reader]
    else: raise ValueError('Choose a .csv or .xlsx file.')
    if len(records)>10000: raise ValueError('Import up to 10,000 rows per file.')
    if records and 'phone' not in records[0]: raise ValueError('The file needs a phone column. Optional columns: name, group, consent.')
    seen = {}
    rules = phone_rules()
    with connect() as c:
        saved = {r['phone']:r for r in c.execute('SELECT phone,name,consent,unsubscribed FROM contacts')}
    existing = {ph:contact_status(r) for ph,r in saved.items()}
    accepted, issues, duplicates, dupes = [], [], 0, []
    def group_lists(group):
        names=[]
        for part in group.split(';'):
            n=clean_list_name(part)
            if n and _plain(n) not in [_plain(x) for x in names]: names.append(n)
        return names
    for i,r in enumerate(records,2):
        try: phone = normalize_phone(r.get('phone'), rules)
        except ValueError:
            issues.append({'row':i,'reason':'Invalid phone number' if rules else 'Invalid Albanian phone number'}); continue
        if phone in seen or (phone in existing and existing[phone] != 'pending'):
            duplicates += 1
            in_file = phone in seen
            group = str(r.get('group') or '').strip()
            dupes.append({'row':i,'phone':phone,'name':str(r.get('name') or '').strip()[:120],'lists':group_lists(group),
                          'reason':'file' if in_file else 'contact','first_row':seen.get(phone),
                          'saved_name':(saved[phone]['name'] or '') if phone in saved else '','status':existing.get(phone,'')})
            continue
        seen[phone] = i
        unsubscribed = str(r.get('unsubscribed','')).strip().lower() in ('yes','true','1','po')
        consent = not unsubscribed and (str(r.get('consent','')).strip().lower() in ('yes','true','1','po') or payload.get('consent') is True)
        if not consent:
            issues.append({'row':i,'reason':'Consent not confirmed'}); continue
        group=str(r.get('group') or '').strip()
        names=group_lists(group)
        accepted.append({'row':i,'name':str(r.get('name') or 'Client')[:120],'phone':phone,'tag':(group or 'Clients')[:80],'lists':names,'consent':1})
    # A repeated row can update the contact only if that person is (or is about to become) a contact who has not opted out.
    coming = {a['phone'] for a in accepted}
    for d in dupes:
        d['can_update'] = d['status'] != 'opted_out' and (d['reason'] == 'contact' or d['phone'] in coming)
    return {'contacts':accepted,'duplicates':duplicates,'duplicate_rows':dupes,'issues':issues,'total':len(records)}

def graph(path, payload=None):
    s = get_settings()
    version = s.get('version','') or DEFAULT_API_VERSION
    if not re.fullmatch(r'v\d+\.\d+', version): raise ValueError('Enter the API version shown in your Meta dashboard, for example v25.0.')
    req = urllib.request.Request('https://graph.facebook.com/'+version+'/'+path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={'Authorization':'Bearer '+s.get('token',''),'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=25) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            err = json.load(e).get('error',{})
            msg = err.get('error_user_msg') or err.get('message') or 'Meta rejected the request'
            more = str((err.get('error_data') or {}).get('details') or '').strip()[:300]            # Meta puts the exact reason here: which value it did not accept
            if more and more.lower() not in msg.lower(): msg += ' (' + more + ')'
        except Exception: msg = 'Meta rejected the request'
        raise ValueError(msg)

FREE_SERVICE_LIMIT = 1000
_usage_cache = {}

def month_start():
    n = datetime.now(TZ)
    return datetime(n.year, n.month, 1, tzinfo=TZ)

def local_usage(start_iso):
    """What Verdant itself has sent this month. Meta's own figures win when available."""
    with connect() as c:
        q = lambda sql, *a: c.execute(sql, a).fetchone()[0] or 0
        ok = "('delivered','read')"; sent = "('accepted','sent','delivered','read')"
        tpl = q(f"SELECT COUNT(*) FROM deliveries d JOIN campaigns p ON p.id=d.campaign WHERE d.created>=? AND d.status IN {ok} AND p.template NOT IN ('','free text')", start_iso)
        tpl_pending = q(f"SELECT COUNT(*) FROM deliveries d JOIN campaigns p ON p.id=d.campaign WHERE d.created>=? AND d.status IN ('accepted','sent') AND p.template NOT IN ('','free text')", start_iso)
        free_campaign = q(f"SELECT COUNT(*) FROM deliveries d JOIN campaigns p ON p.id=d.campaign WHERE d.created>=? AND d.status IN {sent} AND p.template IN ('','free text')", start_iso)
        replies = q(f"SELECT COUNT(*) FROM messages WHERE direction='out' AND created>=? AND status IN {sent}", start_iso)
        incoming = q("SELECT COUNT(*) FROM messages WHERE direction='in' AND created>=?", start_iso)
    return {'templates_delivered': tpl, 'templates_in_transit': tpl_pending, 'free_text_sent': free_campaign + replies, 'incoming': incoming}

def meta_usage(start, end):
    s = get_settings(); waba = s.get('waba', '')
    if s.get('verified') != 'yes' or not waba: raise ValueError('Connect WhatsApp in Settings to see Meta’s usage figures.')
    key = (str(current_db()), int(start.timestamp()) // 3600)
    hit = _usage_cache.get(key)
    if hit and time.time() - hit[0] < 300: return hit[1]
    fields = f'pricing_analytics.start({int(start.timestamp())}).end({int(end.timestamp())}).granularity(DAILY).dimensions(["PRICING_CATEGORY","PRICING_TYPE"])'
    r = graph(waba + '?fields=' + urllib.parse.quote(fields, safe='().,'))
    by_cat, daily = {}, {}
    for block in r.get('pricing_analytics', {}).get('data', []):
        for pt in block.get('data_points', []):
            cat = str(pt.get('pricing_category', 'OTHER')).upper(); vol = int(pt.get('volume', 0) or 0); cost = float(pt.get('cost', 0) or 0)
            e = by_cat.setdefault(cat, {'volume': 0, 'cost': 0.0}); e['volume'] += vol; e['cost'] += cost
            try: day = datetime.fromtimestamp(int(pt.get('start')), TZ).strftime('%Y-%m-%d')
            except (TypeError, ValueError): continue
            d = daily.setdefault(day, {'date': day, 'service': 0, 'paid': 0, 'cost': 0.0})
            if cat == 'SERVICE': d['service'] += vol
            else: d['paid'] += vol
            d['cost'] += cost
    out = {'by_category': by_cat, 'daily': sorted(daily.values(), key=lambda d: d['date'])}
    _usage_cache[key] = (time.time(), out)
    return out

def usage():
    start = month_start(); end = datetime.now(TZ)
    result = {'month': start.strftime('%Y-%m'), 'limit': FREE_SERVICE_LIMIT, 'local': local_usage(start.astimezone(timezone.utc).isoformat()), 'source': 'local', 'meta_error': ''}
    try:
        m = meta_usage(start, end); cats = m['by_category']; g = lambda cat: cats.get(cat, {'volume': 0, 'cost': 0.0})
        known = {'MARKETING', 'UTILITY', 'SERVICE', 'AUTHENTICATION'}
        result.update({'source': 'meta', 'marketing': g('MARKETING'), 'utility': g('UTILITY'), 'service': g('SERVICE'), 'authentication': g('AUTHENTICATION'),
                       'other': {'volume': sum(v['volume'] for k, v in cats.items() if k not in known), 'cost': sum(v['cost'] for k, v in cats.items() if k not in known)},
                       'total_cost': round(sum(v['cost'] for v in cats.values()), 4), 'daily': m['daily']})
        result['service_used'] = result['service']['volume']
    except ValueError as e: result['meta_error'] = str(e)
    except Exception: result['meta_error'] = 'Could not reach Meta right now.'
    if result['source'] == 'local': result['service_used'] = result['local']['free_text_sent']
    result['service_left'] = max(0, FREE_SERVICE_LIMIT - result['service_used'])
    return result

def templates():
    s=get_settings()
    if not s.get('waba','').isdigit(): raise ValueError('Add your WhatsApp Business Account ID first.')
    out=[]; path=s['waba']+'/message_templates?limit=100'
    for _ in range(20):
        page=graph(path); out.extend(page.get('data',[]))
        cursor=page.get('paging',{}).get('cursors',{}).get('after')
        if not page.get('paging',{}).get('next') or not cursor: break
        from urllib.parse import quote
        path=s['waba']+'/message_templates?limit=100&after='+quote(cursor,safe='')
    result=[]; base=public_base()
    for t in out:
        components=t.get('components',[])
        d=tpl.describe(components,t.get('parameter_format'))
        if base:
            for b in d['needs']['url_buttons']: b['tracked']=b['url'].split('{{')[0]==base+'/l/'
        reason=str(t.get('rejected_reason') or '')
        result.append({'name':t['name'],'language':t['language'],'status':t['status'],'category':t.get('category',''),'body':d['body'],'components':components,
                       'supported':d['supported'],'why':d['why'],'needs':d['needs'],'rejected_reason':'' if reason in ('','NONE') else reason})
    return result

# ---- Meta's own button-click counting (template analytics) ----
_insights_probed = {}

# Verdant's saved account id is the Messaging Account (templates and billing). Meta's analytics switch lives on the WhatsApp Account that holds the
# sending number, so these are the ids to try for each number (found with Meta's account listing); the first one that lists the number is remembered.
INSIGHTS_NODE_HINTS = {}      # optional: {phone number id: [analytics account ids to try]}. Left empty in the shared source; the app also finds the account by itself.

def insights_node(notes=None):
    """The account id Meta's analytics calls go to: the WhatsApp Account that lists this sending number, else the saved account id.
    `notes` (a list) receives a short reason for every candidate that could not be confirmed, so a refusal can say what was tried."""
    s = get_settings(); saved = s.get('insights_waba', '')
    if saved.isdigit(): return saved
    for cand in INSIGHTS_NODE_HINTS.get(s.get('phone_id', ''), []):
        try: nums = graph(cand + '/phone_numbers?fields=id&limit=100').get('data', [])
        except ValueError as e:
            if notes is not None: notes.append(f'account …{cand[-4:]} could not be read: {str(e)[:90]}')
            continue
        if any(str(n.get('id')) == s.get('phone_id') for n in nums):
            settings_save({'insights_waba': cand}); return cand
        if notes is not None: notes.append(f'account …{cand[-4:]} does not list this number ({len(nums)} numbers)')
    return s.get('waba', '')

def insights_nodes():
    """Accounts to try, best first: the WhatsApp Account, then the saved (Messaging) account."""
    return [n for n in dict.fromkeys([insights_node(), get_settings().get('waba', '')]) if n]

def insights_templates():
    """Marketing and utility templates of this WhatsApp account, with their ids (Meta counts button clicks only for those)."""
    s = get_settings(); waba = s.get('waba', '')
    if not waba.isdigit(): raise ValueError('Add your WhatsApp Business Account ID in Settings first.')
    out = []; path = waba + '/message_templates?fields=id,name,category&limit=100'
    for _ in range(20):
        page = graph(path); out.extend(page.get('data', []))
        paging = page.get('paging') or {}; cursor = (paging.get('cursors') or {}).get('after')
        if not paging.get('next') or not cursor: break
        path = waba + '/message_templates?fields=id,name,category&limit=100&after=' + urllib.parse.quote(cursor, safe='')
    return [t for t in out if t.get('id') and str(t.get('category', '')).upper() in ('MARKETING', 'UTILITY')]

def insights_fetch(ids, days):
    """Meta's per-day numbers for these templates over the last `days` days, as parsed data points."""
    first = None
    for node in insights_nodes():
        try: return _insights_fetch_from(node, ids, days)
        except ValueError as e: first = first or e
    raise first or ValueError('Add your WhatsApp Business Account ID in Settings first.')

def _insights_fetch_from(node, ids, days):
    points = []
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = int((today - timedelta(days=days)).timestamp())
    metrics = urllib.parse.quote(json.dumps(['SENT', 'DELIVERED', 'READ', 'CLICKED']), safe='')
    for i in range(0, len(ids), 10):
        chunk = ids[i:i + 10]; tids = urllib.parse.quote(json.dumps([int(x) if str(x).isdigit() else x for x in chunk]), safe='')
        got = None; first_error = None
        for end in (int((today + timedelta(days=1)).timestamp()), int(time.time())):        # include today; fall back if Meta will not take a future end
            path = f"{node}/template_analytics?start={start}&end={end}&granularity=DAILY&metric_types={metrics}&template_ids={tids}"
            try:
                got = []; after = ''
                for _ in range(20):
                    page = graph(path + after); got.extend(buttonclicks.parse(page))
                    paging = page.get('paging') or {}; cursor = (paging.get('cursors') or {}).get('after')
                    if not paging.get('next') or not cursor: break
                    after = '&after=' + urllib.parse.quote(cursor, safe='')
                break
            except ValueError as e:
                first_error = first_error or e; got = None
        if got is None: raise first_error
        points.extend(got)
    return points

def insights_sync(days=10):
    """Save Meta's latest numbers (the last week matters: Meta forgets read and click counts after that). Returns how many days were stored."""
    s = get_settings()
    if s.get('insights_on') != 'yes': return 0
    tpls = insights_templates(); names = {str(t['id']): t.get('name') or 'Template' for t in tpls}
    n = 0
    if names:
        points = insights_fetch(list(names), days)
        with LOCK, connect() as c: n = buttonclicks.save(c, points, names)
    settings_save({'insights_sync': now(), 'insights_error': ''})
    return n

def insights_sync_safe(days=10):
    try: return insights_sync(days)
    except ValueError as e:
        settings_save({'insights_error': str(e)[:300]}); log(f'button clicks from Meta: could not update - {e}', key='insights'); return 0

def insights_probe():
    """Is Meta's counting already on for this number? True / False, or None when Meta cannot say."""
    answers = []
    for node in insights_nodes():
        try: answers.append(graph(node + '?fields=is_enabled_for_insights').get('is_enabled_for_insights'))
        except ValueError: pass
    if True in answers: return True
    if False in answers: return False
    try:
        t = insights_templates()
        if not t: return None
        insights_fetch([t[0]['id']], 1); return True
    except ValueError: return False

def insights_enable():
    s = get_settings()
    if s.get('verified') != 'yes' or not s.get('waba', '').isdigit(): raise ValueError('Connect WhatsApp in Settings first.')
    notes = []; node = insights_node(notes)
    try: graph(node + '?is_enabled_for_insights=true', {})
    except ValueError as e:
        detail = f'sent to the WhatsApp account ending {node[-4:]}' + ''.join('; ' + n for n in notes)
        log(f'button clicks from Meta: Meta refused ({e}) - {detail}', key='insights'); raise ValueError(f'{e} ({detail})')
    settings_save({'insights_on': 'yes', 'insights_since': datetime.now(TZ).date().isoformat(), 'insights_error': ''})
    log('button clicks from Meta: turned on for this WhatsApp number')
    insights_sync_safe(3)

def insights_state(refresh=False):
    """What the Links page needs to know about Meta's click counting; with refresh it also asks Meta (at most every 10 minutes)."""
    s = get_settings(); configured = s.get('verified') == 'yes' and s.get('waba', '').isdigit()
    key = str(current_db()); synced = False
    if refresh and configured:
        due = time.time() - _insights_probed.get(key, 0) > 600
        if s.get('insights_on') != 'yes' and due:
            _insights_probed[key] = time.time()
            if insights_probe() is True: settings_save({'insights_on': 'yes', 'insights_since': s.get('insights_since') or '', 'insights_error': ''}); s = get_settings()
        if s.get('insights_on') == 'yes':
            last = s.get('insights_sync', '')
            try: old = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() > 600 if last else True
            except ValueError: old = True
            if old: insights_sync_safe(); synced = True
            s = get_settings()
    return {'configured': configured, 'on': s.get('insights_on') == 'yes', 'since': s.get('insights_since', ''), 'last_sync': s.get('insights_sync', ''), 'error': s.get('insights_error', ''), 'synced': synced}

# ---- link visits from Google Analytics (GA4) ----
GA4_API = 'https://analyticsdata.googleapis.com/v1beta/properties/'
_ga4_tokens = {}
_ga4_busy = threading.Lock()

def google_call(url, body=None, form=None, token=None):
    """One request to Google. `form` (a dict) is sent form-encoded (the sign-in exchange), `body` as JSON. Returns the parsed answer; raises ValueError with a plain-language reason."""
    headers = {}
    if form is not None: data = urllib.parse.urlencode(form).encode(); headers['Content-Type'] = 'application/x-www-form-urlencoded'
    else: data = json.dumps(body).encode() if body is not None else None; headers['Content-Type'] = 'application/json'
    if token: headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        try: err = json.load(e)
        except Exception: err = {}
        raise ValueError(google_reason(e.code, err, url))
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError):
        raise ValueError('Could not reach Google right now. Verdant will try again in a few minutes.')

def google_reason(status, err, url=''):
    """A sentence a person can act on for a refusal from Google (never includes anything from the key)."""
    e = err.get('error')
    detail = str((e.get('message') if isinstance(e, dict) else err.get('error_description') or e) or '').strip()[:240]
    code = str(e.get('status') if isinstance(e, dict) else e or '')
    low = detail.lower()
    if 'oauth2.googleapis.com' in url:
        return 'Google did not accept the key' + (f' ({detail})' if detail else '') + '. If the key was deleted, create a new one in Google Cloud and paste it again.'
    if 'has not been used' in low or 'is disabled' in low or code == 'SERVICE_DISABLED' or 'accessnotconfigured' in low.replace(' ', ''):
        return 'The Google Analytics Data API is switched off for the Google Cloud project of this key. Open the project in Google Cloud, search for “Google Analytics Data API” and press Enable.'
    if status == 403 or code == 'PERMISSION_DENIED':
        return 'Google Analytics does not let this key read that property. In Google Analytics open Admin → Property access management and add the key’s email address with the Viewer role.'
    if status == 404 or 'not found' in low or (status == 400 and 'property' in low):
        return 'Google Analytics does not know that Property ID. In Google Analytics open Admin → Property details and copy the Property ID (a number, not the G- code).'
    if status == 429 or code == 'RESOURCE_EXHAUSTED': return 'Google asked Verdant to slow down. It will try again in a few minutes.'
    return 'Google Analytics refused the request' + (f': {detail}' if detail else f' (error {status})') + '.'

def ga4_token(key):
    cached = _ga4_tokens.get(key['client_email'])
    if cached and cached[1] > time.time() + 120: return cached[0]
    ans = google_call(ga4.TOKEN_URL, form={'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': ga4.sign_jwt(key, time.time())})
    token = ans.get('access_token')
    if not token: raise ValueError('Google did not give Verdant access. Paste the key again.')
    _ga4_tokens[key['client_email']] = (token, time.time() + _int_or(ans.get('expires_in'), 3000))
    return token

def _int_or(v, default):
    try: return int(v)
    except (TypeError, ValueError): return default

def ga4_fetch(prop, key, d0, d1):
    """Visit rows for a date range, as parsed rows."""
    rows = []; offset = 0
    for _ in range(30):
        page = google_call(GA4_API + prop + ':runReport', body=ga4.report_body(d0, d1, offset), token=ga4_token(key))
        raw = page.get('rows') or []
        rows.extend(ga4.parse(page)); offset += len(raw)
        if not raw or offset >= _int_or(page.get('rowCount'), 0): break
    return rows

def ga4_remember_templates():
    """Keep each template's button addresses, so campaigns can be matched to the pages their links open (best effort)."""
    try: tpls = templates()
    except Exception: return
    with LOCK, connect() as c: ga4.store_templates(c, tpls)

def ga4_sync(days=10):
    s = get_settings()
    if s.get('ga4_on') != 'yes' or not s.get('ga4_property'): return 0
    key = ga4.read_key(s.get('ga4_key', ''))
    today = datetime.now(TZ).date()
    rows = ga4_fetch(s['ga4_property'], key, (today - timedelta(days=days)).isoformat(), 'today')
    with LOCK, connect() as c: n = ga4.save(c, rows)
    ga4_remember_templates()
    settings_save({'ga4_sync': now(), 'ga4_error': ''})
    return n

def ga4_sync_safe(days=10):
    if not _ga4_busy.acquire(blocking=False): return 0
    try: return ga4_sync(days)
    except ValueError as e:
        settings_save({'ga4_error': str(e)[:300]}); log(f'link visits from Google Analytics: could not update - {e}', key='ga4'); return 0
    finally: _ga4_busy.release()

def ga4_connect(p):
    """Save the Google key and Property ID, but only after Google has actually answered with them. Reads the last 90 days."""
    raw = str(p.get('property') or '').strip()
    m = re.fullmatch(r'(?:properties/)?(\d{6,12})', raw, re.I)
    if not m:
        raise ValueError('That looks like a Measurement ID (it starts with G-). Enter the Property ID instead: a number of about nine digits, shown in Google Analytics under Admin → Property details.' if raw.upper().startswith('G-')
                         else 'Enter the Property ID: a number of about nine digits, shown in Google Analytics under Admin → Property details.')
    prop = m.group(1)
    text = str(p.get('key') or '').strip()
    key = ga4.read_key(text) if text else None
    if key is None:
        saved = get_settings().get('ga4_key', '')
        if not saved: raise ValueError('Paste the Google key file first.')
        key = ga4.read_key(saved)
    _ga4_tokens.pop(key['client_email'], None)
    today = datetime.now(TZ).date()
    with _ga4_busy:
        rows = ga4_fetch(prop, key, (today - timedelta(days=90)).isoformat(), 'today')
        with LOCK, connect() as c: ga4.save(c, rows)
        settings_save({'ga4_key': json.dumps(key), 'ga4_property': prop, 'ga4_on': 'yes', 'ga4_since': today.isoformat(), 'ga4_sync': now(), 'ga4_error': ''})
    ga4_remember_templates()
    log(f'link visits from Google Analytics: connected to property {prop} ({len(rows)} rows read)')

def ga4_disconnect():
    with LOCK, connect() as c: c.execute("DELETE FROM settings WHERE key IN ('ga4_on','ga4_property','ga4_since','ga4_sync','ga4_error','ga4_key')")
    log('link visits from Google Analytics: disconnected')

def ga4_state(refresh=False, force=False):
    """What the Links page needs to know. With refresh it also reads Google again when the last reading is more than 10 minutes old (or force)."""
    s = get_settings(); on = s.get('ga4_on') == 'yes' and bool(s.get('ga4_property')); synced = False
    if refresh and on:
        last = s.get('ga4_sync', '')
        try: old = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() > 600 if last else True
        except ValueError: old = True
        if old or force: ga4_sync_safe(); synced = True; s = get_settings()
    email = ''
    try: email = json.loads(s.get('ga4_key') or '{}').get('client_email', '')
    except ValueError: pass
    return {'configured': True, 'on': on, 'property': s.get('ga4_property', ''), 'has_key': bool(s.get('ga4_key')), 'service_account': email, 'since': s.get('ga4_since', ''),
            'last_sync': s.get('ga4_sync', ''), 'error': s.get('ga4_error', ''), 'synced': synced}

# ---- money spent on messages (Meta's pricing analytics, kept per day) ----
_spend_busy = threading.Lock()

def spend_ready():
    s = get_settings()
    return s.get('verified') == 'yes' and bool(s.get('waba'))

def spend_fetch(d0, d1):
    """Meta's cost and volume per day and message type from d0 to d1 (dates), as rows ready to store."""
    s = get_settings(); waba = s.get('waba', '')
    if s.get('verified') != 'yes' or not waba: raise ValueError('Connect WhatsApp in Settings to see what you spend on messages.')
    rows = []; a = d0
    while a <= d1:
        b = min(a + timedelta(days=29), d1)
        start = datetime(a.year, a.month, a.day, tzinfo=TZ); end = min(datetime(b.year, b.month, b.day, tzinfo=TZ) + timedelta(days=1), datetime.now(TZ))
        if end > start:
            fields = f'pricing_analytics.start({int(start.timestamp())}).end({int(end.timestamp())}).granularity(DAILY).dimensions(["PRICING_CATEGORY","PRICING_TYPE"])'
            rows += spend.parse(graph(waba + '?fields=' + urllib.parse.quote(fields, safe='().,')), TZ)
        a = b + timedelta(days=1)
    return rows

def spend_sync(days=35):
    """Read Meta again: the last 35 days normally (Meta can still change recent days), the last 90 the first time."""
    first = not get_settings().get('spend_since'); today = datetime.now(TZ).date()
    rows = spend_fetch(today - timedelta(days=90 if first else days), today)
    with LOCK, connect() as c: n = spend.save(c, rows)
    settings_save({'spend_sync': now(), 'spend_error': '', **({'spend_since': today.isoformat()} if first else {})})
    return n

def spend_sync_safe(days=35):
    if not _spend_busy.acquire(blocking=False): return 0
    try: return spend_sync(days)
    except ValueError as e:
        settings_save({'spend_error': str(e)[:300]}); log(f'spend on messages: could not update - {e}', key='spend'); return 0
    except Exception:
        settings_save({'spend_error': 'Could not reach Meta right now.'}); return 0
    finally: _spend_busy.release()

def spend_state(refresh=False, force=False):
    s = get_settings(); ready = spend_ready(); synced = False
    if refresh and ready:
        last = s.get('spend_sync', '')
        try: old = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() > 600 if last else True
        except ValueError: old = True
        if old or force: spend_sync_safe(); synced = True; s = get_settings()
    return {'ready': ready, 'last_sync': s.get('spend_sync', ''), 'error': s.get('spend_error', ''), 'synced': synced}

# ---- media (images, videos and PDFs used as template headers) ----
MEDIA_LIMITS={'IMAGE':5_000_000,'VIDEO':16_000_000,'DOCUMENT':16_000_000}

def sniff_media(data):
    if data[:3]==b'\xff\xd8\xff': return 'image/jpeg','jpg','IMAGE'
    if data[:8]==b'\x89PNG\r\n\x1a\n': return 'image/png','png','IMAGE'
    if data[:5]==b'%PDF-': return 'application/pdf','pdf','DOCUMENT'
    if data[4:8]==b'ftyp': return 'video/mp4','mp4','VIDEO'
    raise ValueError('Use a JPG or PNG picture, an MP4 video, or a PDF document.')

def media_save(filename,data):
    mime,ext,kind=sniff_media(data)
    if len(data)>MEDIA_LIMITS[kind]: raise ValueError(f'{kind.title()} files can be up to {MEDIA_LIMITS[kind]//1_000_000} MB here.')
    mid=hashlib.sha256(data).hexdigest()[:32]
    MEDIA.mkdir(exist_ok=True,parents=True)
    name=re.sub(r'[^\w. \-()]','_',os.path.basename(str(filename or 'file')))[:120] or 'file'
    (MEDIA/(mid+'.'+ext)).write_bytes(data)
    info={'id':mid,'filename':name,'mime':mime,'kind':kind,'size':len(data),'ext':ext}
    (MEDIA/(mid+'.json')).write_text(json.dumps(info))
    return info

def media_info(mid):
    if not re.fullmatch(r'[0-9a-f]{32}',str(mid or '')): raise ValueError('That file is no longer available. Choose it again.')
    try: info=json.loads((MEDIA/(mid+'.json')).read_text())
    except (OSError,ValueError): raise ValueError('That file is no longer available. Choose it again.')
    return info

def media_bytes(info): return (MEDIA/(info['id']+'.'+info['ext'])).read_bytes()

def _meta_error(e):
    try:
        err=json.load(e).get('error',{}); return err.get('error_user_msg') or err.get('message') or 'Meta rejected the file'
    except Exception: return 'Meta rejected the file'

def meta_media_id(mid,kind):
    """Upload a stored file to Meta for this sending number (cached for 25 days) and return the media id."""
    info=media_info(mid)
    if info['kind']!=kind: raise ValueError('This template needs a '+kind.lower()+', but the chosen file is a '+info['kind'].lower()+'.')
    with connect() as c: row=c.execute('SELECT meta_id,at FROM media_cache WHERE media=?',(mid,)).fetchone()
    if row and time.time()-row['at']<25*86400: return row['meta_id']
    s=get_settings(); version=s.get('version','') or DEFAULT_API_VERSION
    boundary='verdant'+secrets.token_hex(12); data=media_bytes(info)
    def field(k,v): return ('--'+boundary+'\r\nContent-Disposition: form-data; name="'+k+'"\r\n\r\n'+v+'\r\n').encode()
    body=field('messaging_product','whatsapp')+field('type',info['mime'])+('--'+boundary+'\r\nContent-Disposition: form-data; name="file"; filename="'+info['id']+'.'+info['ext']+'"\r\nContent-Type: '+info['mime']+'\r\n\r\n').encode()+data+('\r\n--'+boundary+'--\r\n').encode()
    req=urllib.request.Request('https://graph.facebook.com/'+version+'/'+s['phone_id']+'/media',data=body,headers={'Authorization':'Bearer '+s.get('token',''),'Content-Type':'multipart/form-data; boundary='+boundary})
    try:
        with urllib.request.urlopen(req,timeout=120) as r: meta_id=str(json.load(r)['id'])
    except urllib.error.HTTPError as e: raise ValueError(_meta_error(e))
    with connect() as c: c.execute('INSERT OR REPLACE INTO media_cache VALUES(?,?,?)',(mid,meta_id,time.time()))
    return meta_id

def app_id():
    s=get_settings()
    if s.get('app_id','').isdigit(): return s['app_id']
    try: found=str(graph('debug_token?input_token='+urllib.parse.quote(s.get('token',''),safe='')).get('data',{}).get('app_id',''))
    except ValueError: found=''
    if not found.isdigit(): raise ValueError('Verdant could not find your Meta App ID. Add it under Settings, Meta App ID, then try again.')
    settings_save({'app_id':found}); return found

def meta_sample_handle(mid):
    """Upload a stored file as the header sample Meta wants when reviewing a template."""
    info=media_info(mid); s=get_settings(); version=s.get('version','') or DEFAULT_API_VERSION
    start=urllib.request.Request('https://graph.facebook.com/'+version+'/'+app_id()+'/uploads?'+urllib.parse.urlencode({'file_name':info['filename'],'file_length':info['size'],'file_type':info['mime']}),
        data=b'',headers={'Authorization':'Bearer '+s.get('token','')})
    try:
        with urllib.request.urlopen(start,timeout=30) as r: session=json.load(r)['id']
        up=urllib.request.Request('https://graph.facebook.com/'+version+'/'+session,data=media_bytes(info),headers={'Authorization':'OAuth '+s.get('token',''),'file_offset':'0'})
        with urllib.request.urlopen(up,timeout=180) as r: return json.load(r)['h']
    except urllib.error.HTTPError as e: raise ValueError(_meta_error(e))

def media_ref(kind,h,dry=False):
    """Where Meta finds the header file: a public link, or a file uploaded in Verdant."""
    link=str(h.get('link') or '').strip()
    if link:
        if not link.lower().startswith('https://'): raise ValueError('The link to the file must start with https://')
        return {'link':link}
    if not h.get('media'): raise ValueError('Choose the '+kind.lower()+' to send with this template.')
    info=media_info(h['media'])
    if info['kind']!=kind: raise ValueError('This template needs a '+kind.lower()+', but the chosen file is a '+info['kind'].lower()+'.')
    return {'id':'dry'} if dry else {'id':meta_media_id(h['media'],kind)}

def public_base():
    """The web address people reach this computer on (no trailing slash), or '' when it has not been set."""
    return get_settings().get('public_base','').rstrip('/')

def clean_public_base(value):
    v=str(value or '').strip().rstrip('/')
    if not v: return ''
    u=urllib.parse.urlparse(v)
    if u.scheme!='https' or not u.hostname or u.path not in ('','/') or u.query or u.fragment or u.username or '.' not in u.hostname:
        raise ValueError('Enter the public web address like https://your-computer.example.net (https, no path).')
    return 'https://'+u.netloc.lower()

class LinkTracker:
    """Counted links for one message. make() hands out a fresh code per address; save() stores them once the delivery exists.
    A dry tracker (used to check a campaign form) validates addresses but stores nothing."""
    def __init__(self,base,text=True,dry=False):
        self.items=[]; self.dry=dry; self.base=base
        self.config={'prefix':base+'/l/','make':self.make,'text':text}
    def make(self,url,label=''):
        url=str(url or '').strip()
        if not re.match(r'^https?://[^\s]+$',url,re.I) or len(url)>2000: raise ValueError('A link in this message is not a valid web address.')
        if self.dry: return 'dry-run'
        code=secrets.token_urlsafe(6); self.items.append((code,url,str(label or '')[:60])); return code
    def save(self,c,delivery,campaign,contact,phone):
        c.executemany('INSERT INTO links(code,delivery,campaign,contact,phone,url,label,created) VALUES(?,?,?,?,?,?,?,?)',[(code,delivery,campaign,contact,phone,url,label,now()) for code,url,label in self.items])
        return len(self.items)

def send_components(snapshot,params,name,dry=False,track=None):
    return tpl.build_send(snapshot,params,name,media_ref=lambda kind,h:media_ref(kind,h,dry),track=track.config if track else None)

def campaign_template(t,params,track=False):
    """The saved description of how a campaign sends its template (checked now, and used for every message)."""
    comps=t.get('components')
    if comps is None: return None            # a template without details: sent the original way, {{1}} = name
    base=public_base()
    send_components(comps,params or {},'Arta',dry=True,track=LinkTracker(base,text=bool(track),dry=True) if base else None)
    return json.dumps({'values':params or {},'components':comps})


WINDOW_HOURS = 24

def _plain(text):
    text = unicodedata.normalize('NFD', str(text or '').lower())
    return ''.join(ch for ch in text if not unicodedata.combining(ch))

OPT_OUT_WORDS = {'stop','unsubscribe','unsub','optout','ndalo','ndaloni','ndalu','cregjistrohu','cregjistro','cregjistroni','hiqmenga'}
OPT_OUT_PHRASES = ('opt out','mos me shkruaj','mos me shkruani','mos me dergo','mos me dergoni','mos na shkruaj','mos na shkruani','mos me kontakto','mos na kontakto','hiq numrin','hiqe numrin','hiqni numrin','hiqmë nga lista','hiqme nga lista')

def is_opt_out(text):
    """A short message asking to stop (STOP, NDALO, 'mos më shkruaj', ...). Long messages are never treated as opt-outs."""
    plain = _plain(text); words = re.findall(r'\w+', plain)
    if not words or len(words) > 5: return False
    joined = ' '.join(words)
    return any(w in OPT_OUT_WORDS for w in words) or any(_plain(ph) in joined for ph in OPT_OUT_PHRASES)

def contact_status(row):
    return 'opted_out' if row['unsubscribed'] else 'opted_in' if row['consent'] else 'pending'

AUD_REPLIED = 'Replied to us'
AUD_RECENT = 'Replied in the last 24 hours'

def clean_list_name(value):
    return re.sub(r'\s+',' ',str(value or '')).strip()[:60]

def list_name(value):
    name=clean_list_name(value)
    if not name: raise ValueError('Give the list a name, for example Restaurants.')
    return name

def find_list(c, name):
    """A list with this name, ignoring capitals and accents, or None."""
    key=_plain(name).strip()
    for r in c.execute('SELECT id,name FROM lists'):
        if _plain(r['name']).strip()==key: return r
    return None

def ensure_list(c, name):
    r=find_list(c,name)
    if r: return r['id'],r['name']
    return c.execute('INSERT INTO lists(name,created) VALUES(?,?)',(name,now())).lastrowid,name

def member_ids(c, raw):
    """Ids from the browser, reduced to people that really exist."""
    if not isinstance(raw,list) or not raw: raise ValueError('Choose at least one person first.')
    ids=set()
    for x in raw[:20000]:
        try: ids.add(int(x))
        except (TypeError,ValueError): raise ValueError('Choose at least one person first.')
    ids=sorted(ids); found=[]
    for i in range(0,len(ids),500):
        chunk=ids[i:i+500]
        found+=[r[0] for r in c.execute('SELECT id FROM contacts WHERE id IN (%s)'%','.join('?'*len(chunk)),chunk)]
    if not found: raise ValueError('Those people were not found.')
    return found

def add_members(c, list_id, ids):
    before=c.total_changes
    c.executemany('INSERT OR IGNORE INTO list_members(list_id,contact_id) VALUES(?,?)',[(list_id,i) for i in ids])
    return c.total_changes-before

SHARED_LIMIT=5000
IMPORT_KEEP=30

def _chunks(ids,n=500):
    for i in range(0,len(ids),n): yield ids[i:i+n]

def list_delete_preview(c,lid):
    """What deleting a list would do: who is only in it, and who is in other lists too."""
    row=c.execute('SELECT id,name FROM lists WHERE id=?',(lid,)).fetchone()
    if not row: raise ValueError('That list no longer exists.')
    members=c.execute('SELECT ct.id,ct.name,ct.phone,ct.consent,ct.unsubscribed FROM list_members m JOIN contacts ct ON ct.id=m.contact_id WHERE m.list_id=? ORDER BY ct.name COLLATE NOCASE,ct.id',(row['id'],)).fetchall()
    others={}
    for r in c.execute('SELECT m.contact_id,l.name FROM list_members m JOIN lists l ON l.id=m.list_id WHERE m.list_id!=? AND m.contact_id IN (SELECT contact_id FROM list_members WHERE list_id=?) ORDER BY l.name COLLATE NOCASE',(row['id'],row['id'])):
        others.setdefault(r['contact_id'],[]).append(r['name'])
    person=lambda m:{'id':m['id'],'name':m['name'] or '','phone':m['phone'],'status':contact_status(m),'lists':others.get(m['id'],[])}
    only=[m for m in members if m['id'] not in others]; shared=[m for m in members if m['id'] in others]
    return {'id':row['id'],'name':row['name'],'people':len(members),
            'only':{'count':len(only),'opted_out':sum(1 for m in only if m['unsubscribed'])},
            'shared':[person(m) for m in shared[:SHARED_LIMIT]],'shared_total':len(shared)}

def list_delete_apply(c,row,people,shared_delete):
    """Deletes the list. With people='delete', also deletes the people only in it and the shared people the user picked.
    Only the contact record goes: messages, chats and delivery history are never touched, and opted-out people are kept so they are never messaged."""
    deleted=kept_opted_out=0
    if people=='delete':
        picked={int(x) for x in shared_delete if str(x).lstrip('-').isdigit()}
        gone=[]
        for m in c.execute('SELECT ct.id,ct.unsubscribed,EXISTS(SELECT 1 FROM list_members o WHERE o.contact_id=ct.id AND o.list_id!=?) other FROM list_members m JOIN contacts ct ON ct.id=m.contact_id WHERE m.list_id=?',(row['id'],row['id'])).fetchall():
            if m['other'] and m['id'] not in picked: continue
            if m['unsubscribed']: kept_opted_out+=1
            else: gone.append(m['id'])
        for chunk in _chunks(gone):
            q=','.join('?'*len(chunk))
            # Remember the number, so the start-up check that makes contacts of everyone who ever wrote does not bring them back.
            c.execute(f'INSERT OR REPLACE INTO deleted_contacts(phone,at) SELECT phone,? FROM contacts WHERE id IN ({q})',[now()]+chunk)
            c.execute(f"UPDATE deliveries SET status='skipped',error='Contact deleted' WHERE status='queued' AND contact IN ({q})",chunk)
            c.execute(f'DELETE FROM list_members WHERE contact_id IN ({q})',chunk)
            c.execute(f'DELETE FROM contacts WHERE id IN ({q})',chunk)
        deleted=len(gone)
    kept=c.execute('SELECT COUNT(*) FROM list_members WHERE list_id=?',(row['id'],)).fetchone()[0]
    c.execute('DELETE FROM list_members WHERE list_id=?',(row['id'],)); c.execute('DELETE FROM lists WHERE id=?',(row['id'],))
    if auto_list_id(c)==row['id']: c.execute("DELETE FROM settings WHERE key='auto_list'")
    return {'deleted':deleted,'kept':kept,'kept_opted_out':kept_opted_out}

def save_import_run(c,p,result,everyone,used,was_waiting):
    """One saved snapshot per import: what was added, which numbers were duplicates (and what happened to them), and which rows had problems."""
    run=c.execute('INSERT INTO import_runs(at,filename,list_name,total,imported,updated,skipped,duplicates,issues,lists) VALUES(?,?,?,?,?,?,?,?,?,?)',
        (now(),str(p.get('filename') or '')[:200],everyone or '',result['total'],result['imported'],result['updated'],result['skipped'],result['duplicates'],len(result['issues']),json.dumps(used))).lastrowid
    rows=[]
    for r in result['contacts']:
        rows.append((run,r.get('row'),'imported',r['phone'],r['name'],json.dumps(r['lists']+([everyone] if everyone else [])),'was_waiting' if r['phone'] in was_waiting else 'new',''))
    for d in result['duplicate_rows']:
        rows.append((run,d['row'],'duplicate',d['phone'],d['name'],json.dumps(d['lists']+([everyone] if everyone else [])),d['reason'],
                     json.dumps({'first_row':d['first_row'],'saved_name':d['saved_name'],'status':d['status'],'can_update':d['can_update'],'outcome':d.get('outcome','skipped')})))
    for i in result['issues']: rows.append((run,i['row'],'issue','','','[]',i['reason'],''))
    c.executemany('INSERT INTO import_rows(run,row,kind,phone,name,lists,reason,detail) VALUES(?,?,?,?,?,?,?,?)',rows)
    old="SELECT id FROM import_runs ORDER BY id DESC LIMIT -1 OFFSET %d"%IMPORT_KEEP
    c.execute('DELETE FROM import_rows WHERE run IN ('+old+')'); c.execute('DELETE FROM import_runs WHERE id IN ('+old+')')
    return run

def imports_overview(c):
    return [{**dict(r),'lists':json.loads(r['lists'] or '[]')} for r in c.execute('SELECT * FROM import_runs ORDER BY id DESC')]

def import_run_detail(c,rid):
    run=c.execute('SELECT * FROM import_runs WHERE id=?',(rid,)).fetchone()
    if not run: raise ValueError('That import is no longer in the history.')
    rows=[]
    for r in c.execute('SELECT row,kind,phone,name,lists,reason,detail FROM import_rows WHERE run=? ORDER BY row,rowid',(run['id'],)):
        rows.append({'row':r['row'],'kind':r['kind'],'phone':r['phone'],'name':r['name'],'lists':json.loads(r['lists'] or '[]'),'reason':r['reason'],'detail':json.loads(r['detail'] or '{}')})
    return {**dict(run),'lists':json.loads(run['lists'] or '[]'),'rows':rows}

def auto_list_id(c):
    row=c.execute("SELECT value FROM settings WHERE key='auto_list'").fetchone()
    return int(row[0]) if row and str(row[0]).isdigit() else None

def auto_list_add(c, contact_id):
    """People who write to this number for the first time join the list chosen for that, if there is one."""
    lid=auto_list_id(c)
    if lid and c.execute('SELECT 1 FROM lists WHERE id=?',(lid,)).fetchone(): add_members(c,lid,[contact_id])

def lists_overview(c):
    auto=auto_list_id(c)
    rows=c.execute("""SELECT l.id,l.name,COUNT(ct.id) people,COALESCE(SUM(ct.consent=1 AND ct.unsubscribed=0),0) opted_in
        FROM lists l LEFT JOIN list_members m ON m.list_id=l.id LEFT JOIN contacts ct ON ct.id=m.contact_id GROUP BY l.id""").fetchall()
    out=[{'id':r['id'],'name':r['name'],'people':r['people'],'opted_in':r['opted_in'],'auto':r['id']==auto} for r in rows]
    return sorted(out,key=lambda x:(_plain(x['name']),x['id']))

def campaign_prepare(p):
    """Checks a campaign form the same way when it is new and when it is being edited. Returns what to store."""
    name=str(p.get('name','')).strip()
    if not name: raise ValueError('Give the campaign a name.')
    if p.get('repeat') not in ('once','daily','weekly','monthly'): raise ValueError('Choose a valid schedule.')
    if str(p.get('tag','')).startswith('list:'):
        with connect() as c:
            if not c.execute('SELECT 1 FROM lists WHERE id=?',(str(p['tag'])[5:],)).fetchone(): raise ValueError('That list no longer exists. Choose another audience.')
    track=1 if p.get('track') else 0
    if track and not public_base(): raise ValueError('To count link clicks, first enter your public web address in Settings (the address people reach this computer on).')
    status='draft'; date=None; body=str(p.get('body',''))[:4000]; saved=json.dumps({'values':p.get('params') or {},'components':None}) if p.get('template') and p.get('params') else None
    if p.get('schedule'):
        if get_settings().get('verified')!='yes': raise ValueError('Connect and verify WhatsApp in Settings before scheduling.')
        if p.get('template'):
            t=next((t for t in templates() if t['name']==p.get('template') and t['language']==p.get('language') and t['status']=='APPROVED' and t['supported']),None)
            if not t: raise ValueError('Choose a supported, approved Meta template.')
            body=t['body']; saved=campaign_template(t,p.get('params'),track)
        else:
            if p.get('tag')!=AUD_RECENT: raise ValueError('Without a template you can only message “Replied in the last 24 hours”. For any other audience, choose an approved template.')
            if not body.strip(): raise ValueError('Write the message first.')
        date=datetime.fromisoformat(p['next_run']).astimezone(timezone.utc).isoformat()
        if date<=now(): raise ValueError('Choose a future date and time.')
        with connect() as c:
            count=len(audience_contacts(c,p['tag']))
        if not count: raise ValueError('Import opted-in contacts for this audience first.')
        status='scheduled'
    return (name[:120],p.get('kind','Promotion'),body,p.get('template',''),p.get('language','sq'),p.get('tag','All contacts'),p['repeat'],date,status,saved,track)

def contact_add(p):
    """Add one person by hand. Same phone rules as the import; an existing number is never duplicated and an opted-out person stays opted out."""
    phone = normalize_phone(p.get('phone'))
    name = re.sub(r'\s+', ' ', re.sub(r'[\x00-\x1f\x7f]', '', str(p.get('name') or ''))).strip()[:120]
    agreed = p.get('consent') is True
    with LOCK, connect() as c:
        lid, lname = None, ''
        if p.get('list_id') not in (None, ''):
            row = c.execute('SELECT id,name FROM lists WHERE id=?', (p['list_id'],)).fetchone()
            if not row: raise ValueError('That list no longer exists.')
            lid, lname = row['id'], row['name']
        elif clean_list_name(p.get('list')):
            lid, lname = ensure_list(c, list_name(p.get('list')))
        row = c.execute('SELECT * FROM contacts WHERE phone=?', (phone,)).fetchone()
        created = row is None
        if created:
            cid = c.execute("INSERT INTO contacts(name,phone,tag,consent,created,source,status_changed) VALUES(?,?,?,?,?,'manual',?)",
                            (name, phone, 'Added by hand', 1 if agreed else 0, now(), now())).lastrowid
        else:
            cid = row['id']
            if name and not row['name']: c.execute('UPDATE contacts SET name=? WHERE id=?', (name, cid))
            if agreed and not row['consent'] and not row['unsubscribed']:
                c.execute('UPDATE contacts SET consent=1,status_changed=? WHERE id=?', (now(), cid))
        in_list = add_members(c, lid, [cid]) if lid else 0
        status = contact_status(c.execute('SELECT consent,unsubscribed FROM contacts WHERE id=?', (cid,)).fetchone())
        shown = c.execute('SELECT name FROM contacts WHERE id=?', (cid,)).fetchone()['name']
    log(f"contact {'added' if created else 'already there'} by hand: {mask(phone)} ({status.replace('_', ' ')}"
        + (f', list {lname}' if lid else '') + ')')
    return {'ok': True, 'id': cid, 'created': created, 'status': status, 'name': shown, 'phone': phone, 'list': lname, 'added_to_list': bool(in_list)}

def audience_contacts(c, tag):
    """Only opted-in, not opted-out contacts are ever in an audience."""
    q, args = 'SELECT * FROM contacts WHERE consent=1 AND unsubscribed=0', []
    if tag == AUD_REPLIED: q += " AND phone IN (SELECT phone FROM messages WHERE direction='in')"
    elif tag == AUD_RECENT:
        q += " AND phone IN (SELECT phone FROM messages WHERE direction='in' AND created>?)"
        args.append((datetime.now(timezone.utc) - timedelta(hours=WINDOW_HOURS)).isoformat())
    elif tag.startswith('list:'):
        q += ' AND id IN (SELECT contact_id FROM list_members WHERE list_id=?)'
        args.append(int(tag[5:]) if tag[5:].isdigit() else -1)
    elif tag != 'All contacts': q += ' AND tag=?'; args.append(tag)
    return c.execute(q, args).fetchall()

def limit_audience(c, tag):
    """Phone numbers a campaign's audience would reach, for the sending-limit forecast."""
    try: return [r['phone'] for r in audience_contacts(c, tag)]
    except Exception: return []

def limit_sync(force=False):
    """Reads the number's messaging limit and quality rating from Meta (at most every 30 minutes, every 10 after a failure)."""
    s = get_settings()
    if s.get('verified') != 'yes' or not str(s.get('phone_id', '')).isdigit(): return
    try: last = float(s.get('limit_synced_ts') or 0)
    except ValueError: last = 0
    if not force and time.time() - last < (600 if s.get('limit_error') else 1800): return
    try:
        r = graph(s['phone_id'] + '?fields=messaging_limit_tier,quality_rating')
        settings_save({'limit_tier': str(r.get('messaging_limit_tier') or ''), 'limit_quality': str(r.get('quality_rating') or ''), 'limit_error': '', 'limit_synced_ts': str(time.time())})
    except ValueError as e:
        settings_save({'limit_error': str(e)[:200], 'limit_synced_ts': str(time.time())})

def limit_state(detail=False, sync=True):
    """Slots left in the rolling 24 hours for the current sending number. With detail: who holds each slot and what is scheduled."""
    if sync: limit_sync()
    s = get_settings(); cap, source = limit.resolve_cap(s); now = datetime.now(timezone.utc)
    with connect() as c:
        out = limit.summary(c, now, cap)
        out.update({'source': source, 'tier': s.get('limit_tier', ''), 'quality': s.get('limit_quality', ''), 'error': s.get('limit_error', ''), 'verified': s.get('verified') == 'yes'})
        out['blocked'] = limit.blocked(c)['total']
        if detail:
            out['slots'] = limit.slots(c, now)
            fc, _ = limit.forecast(c, now, cap, limit_audience)
            out['upcoming'] = sorted(fc.values(), key=lambda x: x['at'])
    return out

def message_text(m):
    """Readable text for any inbound message type."""
    t = m.get('type', 'message')
    if t == 'text': return m.get('text', {}).get('body', '')
    if t == 'button': return m.get('button', {}).get('text', '')
    if t == 'interactive':
        i = m.get('interactive', {})
        return (i.get('button_reply') or i.get('list_reply') or {}).get('title', '[Interactive reply]')
    if t == 'reaction': return '[Reaction] ' + m.get('reaction', {}).get('emoji', '')
    if t == 'location': return '[Location shared]'
    labels = {'image': 'Photo', 'video': 'Video', 'audio': 'Voice message', 'document': 'Document', 'sticker': 'Sticker', 'contacts': 'Contact card'}
    if t in labels:
        caption = m.get(t, {}).get('caption', '') if isinstance(m.get(t), dict) else ''
        return f'[{labels[t]}]' + (' ' + caption if caption else '')
    return f'[{t} message]'

def chat_phone(raw):
    try: return normalize_phone(raw, None)  # numbers from WhatsApp always arrive with their country code, so the default country must not apply
    except ValueError: return '+' + re.sub(r'\D', '', str(raw))

def window_state(phone):
    """The 24-hour window opens with each message the customer sends."""
    with connect() as c:
        r = c.execute("SELECT MAX(created) FROM messages WHERE phone=? AND direction='in'", (phone,)).fetchone()[0]
    if not r: return {'open': False, 'ends': None}
    ends = datetime.fromisoformat(r) + timedelta(hours=WINDOW_HOURS)
    return {'open': ends > datetime.now(timezone.utc), 'ends': ends.isoformat()}

SENT_STATUSES = ('accepted', 'sent', 'delivered', 'read')

def conversations():
    """Chats people started, plus everyone a campaign or a reply of ours reached (for the "Messaged by us" tab).
    Each row says whether it is a chat (`chat`), whether we messaged the person (`sent`), and which lists and campaigns they belong to."""
    with connect() as c:
        chats = c.execute("SELECT phone,MAX(created) last,SUM(CASE WHEN direction='in' AND seen=0 THEN 1 ELSE 0 END) unread FROM messages GROUP BY phone ORDER BY last DESC").fetchall()
        campaign_sent = {}
        for d in c.execute("SELECT d.phone,d.campaign,d.status,d.created,c.name FROM deliveries d JOIN campaigns c ON c.id=d.campaign WHERE d.status IN (?,?,?,?) ORDER BY d.created,d.id", SENT_STATUSES):
            s = campaign_sent.setdefault(d['phone'], {'campaigns': [], 'last': '', 'status': '', 'name': ''})
            if d['campaign'] not in s['campaigns']: s['campaigns'].append(d['campaign'])
            s['last'], s['status'], s['name'] = d['created'], d['status'], d['name']
        replied = {r[0] for r in c.execute("SELECT DISTINCT phone FROM messages WHERE direction='out' AND status IN (?,?,?,?)", SENT_STATUSES)}
        replies_of = reports.phone_replies(c)
        lists_of = {}
        for r in c.execute('SELECT ct.phone,m.list_id FROM list_members m JOIN contacts ct ON ct.id=m.contact_id'):
            lists_of.setdefault(r['phone'], []).append(r['list_id'])
        contacts = {r['phone']: r for r in c.execute('SELECT id,phone,name,consent,unsubscribed FROM contacts')}
        # The newest 300 chats, plus any older chat with someone we messaged.
        keep = [r for i, r in enumerate(chats) if i < 300 or r['phone'] in campaign_sent or r['phone'] in replied]
        have_chat = {r['phone'] for r in chats}
        out = []
        def extra(phone, is_chat):
            s = campaign_sent.get(phone)
            return {'chat': is_chat, 'sent': bool(s) or phone in replied, 'campaigns': s['campaigns'] if s else [], 'lists': sorted(lists_of.get(phone, [])),
                    'sent_last': s['last'] if s else '', 'sent_preview': ('Campaign: ' + s['name']) if s else '', 'sent_status': s['status'] if s else '',
                    'replies': replies_of.get(phone, [])}
        for r in keep:
            last = c.execute('SELECT body,direction FROM messages WHERE phone=? ORDER BY created DESC,id DESC LIMIT 1', (r['phone'],)).fetchone()
            contact = contacts.get(r['phone'])
            profile = c.execute("SELECT name FROM messages WHERE phone=? AND direction='in' AND name<>'' ORDER BY created DESC LIMIT 1", (r['phone'],)).fetchone()
            out.append({'phone': r['phone'], 'name': (contact and contact['name']) or (profile and profile['name']) or r['phone'],
                        'known': bool(contact), 'status': contact_status(contact) if contact else 'pending', 'unsubscribed': bool(contact and contact['unsubscribed']),
                        'last': r['last'], 'preview': (last['body'] or '')[:90], 'last_direction': last['direction'],
                        'unread': r['unread'] or 0, 'window': window_state(r['phone'])['open'], **extra(r['phone'], True)})
        # People who got a campaign but never wrote back: no messages of theirs, so no open 24-hour window.
        for phone, s in sorted(campaign_sent.items(), key=lambda kv: kv[1]['last'], reverse=True)[:5000]:
            if phone in have_chat: continue
            contact = contacts.get(phone)
            out.append({'phone': phone, 'name': (contact and contact['name']) or phone,
                        'known': bool(contact), 'status': contact_status(contact) if contact else 'pending', 'unsubscribed': bool(contact and contact['unsubscribed']),
                        'last': s['last'], 'preview': 'Campaign: ' + s['name'], 'last_direction': 'campaign',
                        'unread': 0, 'window': False, **extra(phone, False)})
    return out

def unread_count():
    with connect() as c: return c.execute("SELECT COUNT(*) FROM messages WHERE direction='in' AND seen=0").fetchone()[0]

def thread(phone):
    with connect() as c:
        msgs = [dict(r) for r in c.execute('SELECT id,direction,kind,body,status,error,created FROM messages WHERE phone=? ORDER BY created,id LIMIT 500', (phone,))]
        contact = c.execute('SELECT id,name,consent,unsubscribed FROM contacts WHERE phone=?', (phone,)).fetchone()
        # Campaign messages sent to this person, so the thread shows what they replied to.
        for d in c.execute("SELECT d.status,d.error,d.created,c.body,c.name campaign FROM deliveries d JOIN campaigns c ON c.id=d.campaign WHERE d.phone=? AND d.status IN ('accepted','sent','delivered','read','failed') ORDER BY d.created", (phone,)):
            body = (d['body'] or '').replace('{{1}}', (contact['name'] if contact else '') or '')
            msgs.append({'id': None, 'direction': 'out', 'kind': 'template', 'body': body, 'status': d['status'], 'error': d['error'] or '', 'created': d['created']})
        profile = c.execute("SELECT name FROM messages WHERE phone=? AND direction='in' AND name<>'' ORDER BY created DESC LIMIT 1", (phone,)).fetchone()
    msgs.sort(key=lambda m: m['created'] or '')
    return {'phone': phone, 'name': (contact and contact['name']) or (profile and profile['name']) or phone,
            'unsubscribed': bool(contact and contact['unsubscribed']), 'status': contact_status(contact) if contact else 'pending', 'contact_id': contact['id'] if contact else None, 'window': window_state(phone), 'messages': msgs}

def send_reply(phone, text):
    s = get_settings()
    if s.get('verified') != 'yes': raise ValueError('Connect WhatsApp in Settings first.')
    text = str(text or '').strip()
    if not text: raise ValueError('Write a message first.')
    if len(text) > 4096: raise ValueError('Messages can be at most 4096 characters.')
    with connect() as c:
        contact = c.execute('SELECT unsubscribed FROM contacts WHERE phone=?', (phone,)).fetchone()
        has_chat = c.execute('SELECT 1 FROM messages WHERE phone=? LIMIT 1', (phone,)).fetchone()
    if not has_chat: raise ValueError('This person has not written to you.')
    if contact and contact['unsubscribed']: raise ValueError('This person asked to stop receiving messages.')
    with connect() as c:
        latest = c.execute("SELECT body FROM messages WHERE phone=? AND direction='in' ORDER BY created DESC,id DESC LIMIT 1", (phone,)).fetchone()
    if latest and is_opt_out(latest['body']): raise ValueError('This person asked to stop receiving messages.')
    if not window_state(phone)['open']: raise ValueError('The 24-hour window is closed. Send an approved template to start a new conversation.')
    with LOCK, connect() as c:
        row = c.execute("INSERT INTO messages(phone,direction,kind,body,status,created,seen) VALUES(?,'out','text',?,'sending',?,1)", (phone, text, now())).lastrowid
    try:
        result = graph(s['phone_id'] + '/messages', {'messaging_product': 'whatsapp', 'to': phone.lstrip('+'), 'type': 'text', 'text': {'body': text, 'preview_url': False}})
        status, wa_id, error = 'accepted', result['messages'][0]['id'], ''
    except ValueError as e: status, wa_id, error = 'failed', None, str(e)
    except Exception: status, wa_id, error = 'uncertain', None, 'Connection interrupted. Check WhatsApp before resending.'
    with connect() as c: c.execute('UPDATE messages SET status=?,wa_id=?,error=? WHERE id=?', (status, wa_id, error, row))
    log(f'reply to {mask(phone)}: {status}')
    if status == 'failed': raise ValueError(error)
    return {'status': status, 'error': error}

def next_occurrence(iso, repeat):
    d=datetime.fromisoformat(iso).astimezone(TZ)
    if repeat=='daily': d+=timedelta(days=1)
    elif repeat=='weekly': d+=timedelta(days=7)
    elif repeat=='monthly':
        month=d.month%12+1; year=d.year+(d.month==12)
        d=d.replace(year=year,month=month,day=min(d.day,calendar.monthrange(year,month)[1]))
    else: return None
    return d.astimezone(timezone.utc).isoformat()

# A scheduled campaign only goes out within this long after its time. If the computer was off or asleep and the time passed, it is NOT sent late.
MISSED_GRACE = timedelta(minutes=15)

def is_missed(next_run, at=None):
    """True when a scheduled time passed more than the grace window ago."""
    try: due = datetime.fromisoformat(next_run)
    except (TypeError, ValueError): return False
    return (datetime.fromisoformat(at) if at else datetime.now(timezone.utc)) - due > MISSED_GRACE

# Verdant notes every few seconds that it is running. If that note is older than ALIVE_GAP when it next runs, the computer was off, asleep or
# Verdant was closed, so a send that was part-way through is STOPPED, never carried on by itself. People not yet reached are marked unsent
# and can be retried by hand; anyone who was already sent the message is never in that retry.
ALIVE_GAP = timedelta(minutes=3)
UNSENT = 'Not sent: the computer was off or Verdant was not running.'

def heartbeat(c):
    """Records that Verdant is running. True when it was not running for longer than ALIVE_GAP before now."""
    row = c.execute('SELECT at FROM alive WHERE id=1').fetchone(); t = datetime.now(timezone.utc)
    gap = bool(row) and t - datetime.fromisoformat(row['at']) > ALIVE_GAP
    if not row or gap or t - datetime.fromisoformat(row['at']) > timedelta(seconds=10):
        c.execute('INSERT OR REPLACE INTO alive(id,at) VALUES(1,?)', (t.isoformat(),))
    return gap

def interrupt_sends(c):
    """Stops every send that was waiting to go out. One-time campaigns become Interrupted; the people left are marked unsent."""
    for r in c.execute("SELECT DISTINCT d.campaign,p.name FROM deliveries d JOIN campaigns p ON p.id=d.campaign WHERE d.status='queued' AND p.status IN ('active','scheduled')").fetchall():
        n = c.execute("UPDATE deliveries SET status='cancelled',error=? WHERE campaign=? AND status='queued'", (UNSENT, r['campaign'])).rowcount
        c.execute("UPDATE campaigns SET status='interrupted' WHERE id=? AND status='active'", (r['campaign'],))
        log(f"campaign {r['name']} was cut off while sending ({n} people not reached). It was stopped, not continued.")

def retry_ids(c, campaign):
    """Deliveries a retry may send: people never reached or whose message failed, and nobody who already has the message."""
    done = {r[0] for r in c.execute("SELECT contact FROM deliveries WHERE campaign=? AND status NOT IN ('failed','cancelled','skipped','queued')", (campaign,))}
    rows = c.execute("SELECT id,contact FROM deliveries WHERE campaign=? AND (status='failed' OR (status='cancelled' AND error=?))", (campaign, UNSENT)).fetchall()
    return [r['id'] for r in rows if r['contact'] not in done]

def tick():
    with LOCK, connect() as c:
        if heartbeat(c): interrupt_sends(c)
    s=get_settings()
    if s.get('verified')!='yes': return
    with LOCK, connect() as c:
        due=c.execute("SELECT * FROM campaigns WHERE status='scheduled' AND next_run<=?",(now(),)).fetchall()
        for p in due:
            if is_missed(p['next_run']):
                # Too late: never fire a schedule that was missed. A one-time campaign is marked missed so it can be rescheduled or copied;
                # a repeating one skips this time and waits for its next one.
                nxt=next_occurrence(p['next_run'],p['repeat'])
                while nxt and nxt<=now(): nxt=next_occurrence(nxt,p['repeat'])
                if nxt: c.execute('UPDATE campaigns SET next_run=? WHERE id=?',(nxt,p['id']))
                else: c.execute("UPDATE campaigns SET status='missed' WHERE id=?",(p['id'],))
                log(f"campaign {p['name']} was due {p['next_run']} but the app was not running; it was not sent late" + (' (next run kept)' if nxt else ' (marked missed)'))
                continue
            contacts=audience_contacts(c,p['tag'])
            c.executemany("INSERT OR IGNORE INTO deliveries(campaign,run,contact,phone,status,created) VALUES(?,?,?,?, 'queued',?)",[(p['id'],p['next_run'],x['id'],x['phone'],now()) for x in contacts])
            nxt=next_occurrence(p['next_run'],p['repeat'])
            while nxt and nxt<=now(): nxt=next_occurrence(nxt,p['repeat'])
            c.execute('UPDATE campaigns SET next_run=?,status=? WHERE id=?',(nxt,'scheduled' if nxt else 'active',p['id']))
        row=c.execute("SELECT d.*,p.template,p.language,p.body,p.params,p.track,ct.name,ct.unsubscribed,ct.consent FROM deliveries d JOIN campaigns p ON p.id=d.campaign JOIN contacts ct ON ct.id=d.contact WHERE d.status='queued' AND p.status IN ('active','scheduled') ORDER BY d.id LIMIT 1").fetchone()
        if not row: return
        if row['unsubscribed'] or not row['consent']:
            c.execute("UPDATE deliveries SET status='skipped',error='Contact unsubscribed' WHERE id=?",(row['id'],)); return
        free_text=not row['template']
        if free_text:
            # Free text is only allowed while the customer's 24-hour window is open.
            last=c.execute("SELECT MAX(created) FROM messages WHERE phone=? AND direction='in'",(row['phone'],)).fetchone()[0]
            if not last or datetime.fromisoformat(last)+timedelta(hours=WINDOW_HOURS)<=datetime.now(timezone.utc) or is_opt_out(c.execute("SELECT body FROM messages WHERE phone=? AND direction='in' ORDER BY created DESC,id DESC LIMIT 1",(row['phone'],)).fetchone()[0]):
                c.execute("UPDATE deliveries SET status='skipped',error='24-hour window closed (or they asked to stop). Free text cannot be sent.' WHERE id=?",(row['id'],)); return
        c.execute("UPDATE deliveries SET status='sending' WHERE id=?",(row['id'],))
    base=public_base(); tracker=LinkTracker(base) if base else None
    if free_text:
        text=row['body'].replace('{{1}}',row['name'] or 'there')
        if row['track'] and tracker: text=tpl.track_text(text,tracker.config)
        payload={'messaging_product':'whatsapp','to':row['phone'].lstrip('+'),'type':'text','text':{'body':text[:4096],'preview_url':False}}
    else:
        template={'name':row['template'],'language':{'code':row['language']}}
        try:
            if row['params']:
                saved=json.loads(row['params'])
                if tracker: tracker.config['text']=bool(row['track'])
                components=send_components(saved['components'],saved['values'],row['name'],track=tracker)
                if components: template['components']=components
            elif '{{1}}' in row['body']: template['components']=[{'type':'body','parameters':[{'type':'text','text':row['name'] or 'Client'}]}]
        except Exception as e:
            reason=str(e) if isinstance(e,ValueError) else 'Could not prepare the file for this message.'
            log(f"send to {mask(row['phone'])} (campaign {row['campaign']}): failed - {reason}")
            with LOCK, connect() as c: c.execute('UPDATE deliveries SET status=?,error=? WHERE id=?',('failed',reason,row['id']))
            return
        payload={'messaging_product':'whatsapp','to':row['phone'].lstrip('+'),'type':'template','template':template}
    if tracker and tracker.items:
        with LOCK, connect() as c: tracker.save(c,row['id'],row['campaign'],row['contact'],row['phone'])
    try:
        result=graph(s['phone_id']+'/messages',payload)
        mid=result['messages'][0]['id']; status='accepted'; error=''
    except ValueError as e: mid=''; status='failed'; error=str(e)
    except Exception: mid=''; status='uncertain'; error='Connection interrupted. Check WhatsApp before resending.'
    log(f"send to {mask(row['phone'])} (campaign {row['campaign']}): {status}" + (f" - {error}" if error else ''))
    with LOCK, connect() as c:
        c.execute('UPDATE deliveries SET status=?,message_id=?,error=? WHERE id=?',(status,mid,error,row['id']))
        if status=='failed': c.execute('DELETE FROM links WHERE delivery=?',(row['id'],))
        c.execute("UPDATE campaigns SET status='completed' WHERE status='active' AND NOT EXISTS(SELECT 1 FROM deliveries WHERE campaign=campaigns.id AND status IN ('queued','sending'))")

_insights_next = {}
_ga4_next = {}
_spend_next = {}

def worker():
    while True:
        try:
            for path in all_paths():
                with use_db(path):
                    try: tick()
                    except Exception as e: log(f'sender error: {type(e).__name__}: {e}', key='sender' + str(path))
                    try:
                        if time.time() >= _insights_next.get(str(path), 0):
                            _insights_next[str(path)] = time.time() + 1800
                            if get_settings().get('insights_on') == 'yes': insights_sync_safe()
                    except Exception as e: log(f'sender error: {type(e).__name__}: {e}', key='insights' + str(path))
                    try:
                        if time.time() >= _spend_next.get(str(path), 0):
                            _spend_next[str(path)] = time.time() + 1800
                            if spend_ready(): spend_sync_safe()
                    except Exception as e: log(f'sender error: {type(e).__name__}: {e}', key='spend' + str(path))
                    try:
                        if time.time() >= _ga4_next.get(str(path), 0):
                            _ga4_next[str(path)] = time.time() + 1800
                            if get_settings().get('ga4_on') == 'yes': ga4_sync_safe()
                    except Exception as e: log(f'sender error: {type(e).__name__}: {e}', key='ga4' + str(path))
        except Exception as e: log(f'sender error: {type(e).__name__}: {e}', key='sender')
        time.sleep(1) # conservative one-request-per-second queue


# ---------- Product catalogue (per sending number) ----------
CAT_FIELDS = 'retailer_id,name,price,image_url,availability,visibility'
CAT_MAX = 3000
CAT_MAX_PICK = 30
CAT_IMG = DATA / 'catalog-img'

def token_report():
    """What Meta says this access token may do, or None when Meta cannot be asked. Never raises."""
    try: d = graph('debug_token?input_token=' + urllib.parse.quote(get_settings().get('token', ''), safe='')).get('data') or {}
    except Exception: return None
    cats = []
    for g in d.get('granular_scopes') or []:
        if g.get('scope') == 'catalog_management': cats = [str(x) for x in g.get('target_ids') or []]
    return {'scopes': sorted(str(x) for x in d.get('scopes') or []), 'catalogs': cats, 'valid': d.get('is_valid', True) is not False, 'user': str(d.get('user_id') or '')}

def _token_problem(rep):
    """A plain-language reason when the token itself is the problem, else None."""
    if not rep: return None
    if not rep['valid']: return 'Meta says your access token is no longer valid. In Meta Business Settings → System users, click Generate token and paste the new one in Settings → Access token.'
    if 'catalog_management' not in rep['scopes']:
        have = ', '.join(rep['scopes']) or 'nothing Meta lists'
        return ('Your access token does not have the “catalog_management” permission (it has: ' + have + '). In Meta Business Settings → System users, click Generate token, choose your app, '
                'tick catalog_management and paste the new token in Settings → Access token on your first number. Giving the system user the catalogue is not enough on its own.')
    return None

SMB_MESSAGE = ('Meta does not let Verdant look up the catalogue of a number that is also used in the WhatsApp Business app (it answers “SMB business type”), and Verdant could not find the catalogue another way. '
               'Paste the Catalogue ID instead: in Commerce Manager open Catalogs, click the catalogue and copy the ID shown at the top. Put it in Settings → Product catalogue and click Load catalogue. If Meta then says the catalogue does not exist, use Import products in the same place: a file or a pasted list of your products works instead.')

def _catalog_error(e):
    msg = str(e)
    if 'SMB business type' in msg: return ValueError(SMB_MESSAGE)
    if re.search(r'permission|\(#(?:10|100|200|298)\)|catalog_management|access token|Unsupported get request|does not exist', msg, re.I):
        rep = token_report()
        problem = _token_problem(rep)
        if problem: return ValueError(problem)
        if rep:
            seen = (' This token can see catalogue' + ('s ' if len(rep['catalogs']) > 1 else ' ') + ', '.join(rep['catalogs']) + '.') if rep['catalogs'] else ''
            return ValueError('The token has the catalogue permission, but Meta still would not let Verdant read this catalogue. In Meta Business Settings → System users, open your system user → Add assets → Catalogs and give it Full access to this catalogue (or check that the ID is right). Click “Check catalogue access” in Settings to see exactly what the token can reach. Catalogues made by the WhatsApp Business app are often closed to the API even then: use Import products in Settings → Product catalogue to bring in your product list from a file instead.' + seen + ' Meta said: ' + msg)
        return ValueError('Meta would not let Verdant read this catalogue. Give your access token the “catalog_management” permission and add the catalogue to your system user (Meta Business Settings → Users → System users → Add assets → Catalogs). Meta said: ' + msg)
    return ValueError(msg)

def catalog_candidates():
    """Catalogues this token can reach, found without the WhatsApp account. Meta refuses the account lookup for numbers that are also used in the WhatsApp Business app."""
    rep = token_report() or {}
    ids = list(rep.get('catalogs') or [])
    if rep.get('user'):
        try: ids += [str(x.get('id', '')) for x in graph(rep['user'] + '/assigned_product_catalogs?fields=id,name').get('data') or []]
        except ValueError: pass
    out, seen = [], set()
    for cid in ids:
        if not cid.isdigit() or cid in seen: continue
        seen.add(cid)
        try: info = graph(cid + '?fields=name,product_count')
        except ValueError: continue                                   # not readable with this token: do not offer it
        title = str(info.get('name') or 'Catalogue')
        out.append({'id': cid, 'title': title, 'name': title + (f" · {info['product_count']} products" if info.get('product_count') is not None else '')})
    return out

def catalog_discover():
    """(catalogues found, whether Meta refused the account lookup because of the SMB business type)."""
    s = get_settings(); found = []; blocked = False
    if s.get('waba', '').isdigit():
        try:
            try: r = graph(s['waba'] + '/product_catalogs?fields=id,name')
            except ValueError as e:
                if '#100' not in str(e): raise
                r = graph(s['waba'] + '/product_catalogs')          # some accounts refuse extra parameters on this edge
            found = [{'id': str(x['id']), 'title': str(x.get('name') or 'Catalogue'), 'name': str(x.get('name') or 'Catalogue')} for x in (r.get('data') or []) if str(x.get('id', '')).isdigit()]
        except ValueError as e:
            if 'SMB business type' not in str(e): raise _catalog_error(e)
            blocked = True
    elif not s.get('catalog_id'): raise ValueError('Add your WhatsApp Business Account ID in Settings first, or paste the Catalogue ID.')
    if not found: found = catalog_candidates()
    return found, blocked

def catalog_fetch(cid):
    items, after, pages, seen = [], None, 0, set()
    while True:
        q = 'fields=' + CAT_FIELDS + '&limit=100' + ('&after=' + urllib.parse.quote(after, safe='') if after else '')
        try: r = graph(cid + '/products?' + q)
        except ValueError as e: raise _catalog_error(e)
        for x in r.get('data') or []:
            rid = str(x.get('retailer_id') or '').strip()[:100]
            if not rid or rid in seen: continue
            seen.add(rid)
            items.append({'retailer_id': rid, 'name': str(x.get('name') or rid)[:150], 'price': str(x.get('price') or '')[:40], 'image': str(x.get('image_url') or '')[:2000],
                          'availability': str(x.get('availability') or '')[:30], 'visibility': str(x.get('visibility') or '')[:30]})
        paging = r.get('paging') or {}
        after = (paging.get('cursors') or {}).get('after')
        pages += 1
        if not paging.get('next') or not after or len(items) >= CAT_MAX or pages >= 60: break
    return items[:CAT_MAX]

def _img_dir():
    d = CAT_IMG / current_db().stem
    return d

def _img_key(url): return hashlib.sha1(url.encode()).hexdigest()[:24]

def catalog_sync(chosen_id=None):
    """Load the catalogue linked to this number from Meta and keep a local copy for the product picker."""
    s = get_settings()
    if not s.get('token'): raise ValueError('Add your access token in Settings first.')
    cid = str(chosen_id or '').strip() or s.get('catalog_id', '')
    if cid and not cid.isdigit(): raise ValueError('The catalogue ID must contain only digits.')
    name = s.get('catalog_name', '') if cid and cid == s.get('catalog_id') else ''
    if not cid:
        found, blocked = catalog_discover()
        if not found:
            problem = _token_problem(token_report())
            if problem: raise ValueError(problem)
            if blocked: raise ValueError(SMB_MESSAGE)
            raise ValueError('Meta lists no catalogue for the WhatsApp account ID saved in Settings (' + s.get('waba', '') + '). Either that is not the account the catalogue is connected to, or it is not connected yet (WhatsApp Manager → Account tools → Catalogue). You can skip this: paste the Catalogue ID from Commerce Manager into Settings → Product catalogue and click Load catalogue.')
        if len(found) > 1: return {'choose': found}
        cid, name = found[0]['id'], found[0].get('title') or found[0]['name']
    items = catalog_fetch(cid)
    if not name:
        try: name = str(graph(cid + '?fields=name').get('name') or '')
        except ValueError: name = ''
    with LOCK, connect() as c:
        c.execute('DELETE FROM catalog_items')
        c.executemany('INSERT INTO catalog_items(retailer_id,name,price,image,availability,visibility,pos) VALUES(?,?,?,?,?,?,?)',
                      [(x['retailer_id'], x['name'], x['price'], x['image'], x['availability'], x['visibility'], i) for i, x in enumerate(items)])
    settings_save({'catalog_id': cid, 'catalog_name': name or 'Catalogue', 'catalog_synced': now(), 'catalog_source': 'meta'})
    _prune_pictures()
    log(f'catalogue loaded: {len(items)} products')
    return {'ok': True, 'count': len(items), 'name': name or 'Catalogue'}

def _prune_pictures():
    """Forget cached pictures of products that are no longer in the local catalogue."""
    with connect() as c: keep = {_img_key(r['image']) for r in c.execute("SELECT image FROM catalog_items WHERE image!=''")}
    d = _img_dir()
    if d.is_dir():
        for f in d.iterdir():
            if f.stem not in keep:
                try: f.unlink()
                except OSError: pass

# ---------- product list typed, pasted or exported by hand: used when Meta will not let the API read a catalogue ----------
IMPORT_COLS = {
    'id': ('id', 'retailer id', 'retailerid', 'content id', 'contentid', 'sku', 'code', 'kodi', 'kod', 'item id', 'product id', 'ref', 'reference'),
    'name': ('title', 'name', 'product name', 'item name', 'product', 'emri', 'produkti', 'emertimi'),
    'price': ('price', 'cmimi', 'cmim'),
    'image': ('image link', 'image url', 'image', 'photo', 'picture', 'foto', 'imazh'),
    'availability': ('availability', 'stock'),
}
_STOCK = ('in stock', 'out of stock', 'preorder', 'available for order', 'discontinued')

def _fold(text):
    t = unicodedata.normalize('NFKD', str(text or '').strip().lower())
    return re.sub(r'[\s_\-]+', ' ', ''.join(ch for ch in t if not unicodedata.combining(ch))).strip()

def _table_rows(payload):
    """Rows of cells from an uploaded .csv/.tsv/.txt/.xlsx file or from pasted text."""
    if payload.get('data'):
        raw = base64.b64decode(payload['data'], validate=True)
        if len(raw) > 5_000_000: raise ValueError('Maximum file size is 5 MB.')
        fname = str(payload.get('filename') or '').lower()
        if fname.endswith('.xlsx'):
            import zipfile
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    if sum(i.file_size for i in z.infolist()) > 30_000_000: raise ValueError('Workbook is too large when expanded.')
                book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            except zipfile.BadZipFile: raise ValueError('That does not look like an Excel (.xlsx) file.')
            def cell(v):
                if isinstance(v, float) and v.is_integer(): v = int(v)
                return '' if v is None else str(v).strip()
            rows = [[cell(v) for v in r] for _, r in zip(range(CAT_MAX + 12), book.active.iter_rows(values_only=True))]
            book.close()
            return rows
        if not fname.endswith(('.csv', '.tsv', '.txt')): raise ValueError('Choose a .csv or .xlsx file, or paste the list into the box.')
        try: text = raw.decode('utf-8-sig')
        except UnicodeDecodeError: text = raw.decode('cp1252', errors='replace')
    else: text = str(payload.get('text') or '')
    if len(text) > 5_000_000: raise ValueError('That is too much text. Import up to 5 MB at a time.')
    first = next((ln for ln in text.splitlines() if ln.strip()), '')
    delim = max(('\t', ';', ',', '|'), key=lambda d: (first.count(d), -'\t;,|'.index(d)))
    if not first.count(delim): delim = ','
    try: return [r for _, r in zip(range(CAT_MAX + 12), csv.reader(io.StringIO(text), delimiter=delim))]
    except csv.Error: raise ValueError('I could not read that as a table. Put one product on each line: code, name, price, picture link.')

def parse_products(payload):
    """Turn a table into catalogue items. A heading row is recognised by its column names; without one the order is
    code, name, price, picture link."""
    rows = [[str(c or '').strip() for c in r] for r in _table_rows(payload)]
    rows = [r for r in rows if any(r)]
    if not rows: raise ValueError('There is nothing to import yet. Choose a file or paste your products.')
    head = [_fold(c) for c in rows[0]]
    cols = {}
    for k, names in IMPORT_COLS.items():
        for n in names:                                   # the first name in the list that the heading row has wins
            if n in head: cols[k] = head.index(n); break
    if cols:
        if 'id' not in cols: raise ValueError('I could not find the column with the product codes. Name its heading “code”, “id” or “sku”.')
        data, used = rows[1:], {k: rows[0][i] for k, i in cols.items()}
    else: cols, data, used = {'id': 0, 'name': 1, 'price': 2, 'image': 3}, rows, None
    items, seen, skipped = [], set(), 0
    for r in data:
        get = lambda k: r[cols[k]].strip() if k in cols and cols[k] < len(r) else ''
        rid = get('id')[:100]
        if not rid or rid in seen: skipped += 1; continue
        seen.add(rid)
        img = get('image')
        stock = get('availability').lower()
        items.append({'retailer_id': rid, 'name': get('name')[:150], 'price': get('price')[:40], 'image': img[:2000] if re.match(r'https?://', img, re.I) else '',
                      'availability': stock if stock in _STOCK else '', 'visibility': ''})
    if not items: raise ValueError('I found no products. Every row needs a product code.')
    if len(items) > CAT_MAX: raise ValueError(f'Import up to {CAT_MAX} products at a time.')
    return items, {'count': len(items), 'skipped': skipped, 'columns': used,
                   'sample': [{'id': x['retailer_id'], 'name': x['name'] or x['retailer_id'], 'price': x['price']} for x in items[:5]]}

LINK_RE = re.compile(r'(?:wa\.me/p/|whatsapp\.com/product/)(\d{6,})', re.I)

def _link_ids(p):
    """Product IDs found in pasted WhatsApp product links (wa.me/p/<id>/<number>), in order, without repeats."""
    if p.get('data'): return []
    out = []
    for m in LINK_RE.finditer(str(p.get('text') or '')):
        if m.group(1) not in out: out.append(m.group(1))
    return out

def catalog_from_links(ids, keep):
    """Ask Meta for the code, name, price and picture of each product a pasted link points to."""
    if not get_settings().get('token'): raise ValueError('Add your access token in Settings first.')
    items, failed, seen = [], [], set()
    for pid in ids:
        try: x = graph(pid + '?fields=' + CAT_FIELDS)
        except ValueError as e: failed.append({'id': pid, 'error': str(e)[:300]}); continue
        rid = str(x.get('retailer_id') or '').strip()[:100]
        if not rid: failed.append({'id': pid, 'error': 'Meta gave no product code for it.'}); continue
        if rid in seen: continue
        seen.add(rid)
        items.append({'retailer_id': rid, 'name': str(x.get('name') or '')[:150], 'price': str(x.get('price') or '')[:40], 'image': str(x.get('image_url') or '')[:2000],
                      'availability': str(x.get('availability') or '')[:30], 'visibility': str(x.get('visibility') or '')[:30]})
    if not items:
        raise ValueError('Meta would not let Verdant read ' + ('this product' if len(ids) == 1 else 'these products') + ' (catalogues made in the WhatsApp Business app are often closed to the API). '
                         'Import a file or a pasted list of codes instead. Meta said: ' + failed[0]['error'])
    total = _store_items(items, keep)
    log(f'products read from links: {len(items)} of {len(ids)} ({total} in total)')
    return {'ok': True, 'stored': True, 'links': len(ids), 'count': len(items), 'total': total, 'failed_count': len(failed), 'failed': failed[:5]}

def catalog_import(p):
    """Preview (default) or store (commit) a product list for this number. keep=True adds to the products already here.
    Pasted WhatsApp product links are looked up with Meta; anything else is read as a table."""
    keep = p.get('keep') is True
    ids = _link_ids(p)
    if ids:
        if len(ids) > 100: raise ValueError('Paste up to 100 product links at a time.')
        if not p.get('commit'): return {'ok': True, 'stored': False, 'links': len(ids), 'count': len(ids), 'skipped': 0, 'columns': None, 'sample': []}
        return catalog_from_links(ids, keep)
    items, info = parse_products(p)
    if not p.get('commit'): return dict(info, ok=True, stored=False)
    total = _store_items(items, keep)
    log(f'products imported: {len(items)} ({"added to the list" if keep else "replaced the list"}, {total} in total)')
    return dict(info, ok=True, stored=True, total=total)

def _store_items(items, keep):
    """Write items to the local catalogue: add to it (keep) or replace it. Returns how many products it now holds."""
    with LOCK, connect() as c:
        old = {r['retailer_id']: dict(r) for r in c.execute('SELECT * FROM catalog_items')} if keep else {}
        if len(old) + sum(1 for x in items if x['retailer_id'] not in old) > CAT_MAX: raise ValueError(f'A catalogue can hold up to {CAT_MAX} products.')
        nxt, rows = max((o['pos'] for o in old.values()), default=-1) + 1, []
        for x in items:
            o = old.get(x['retailer_id'])
            if o: rows.append((x['retailer_id'], x['name'] or o['name'], x['price'] or o['price'], x['image'] or o['image'], x['availability'] or o['availability'], x.get('visibility') or o['visibility'], o['pos']))
            else: rows.append((x['retailer_id'], x['name'] or x['retailer_id'], x['price'], x['image'], x['availability'], x.get('visibility', ''), nxt)); nxt += 1
        if not keep: c.execute('DELETE FROM catalog_items')
        c.executemany('INSERT OR REPLACE INTO catalog_items(retailer_id,name,price,image,availability,visibility,pos) VALUES(?,?,?,?,?,?,?)', rows)
        total = c.execute('SELECT COUNT(*) FROM catalog_items').fetchone()[0]
    s = get_settings()
    settings_save({'catalog_name': s.get('catalog_name') if keep and s.get('catalog_name') else 'Imported list', 'catalog_synced': now(), 'catalog_source': 'import'})
    _prune_pictures()
    return total

def catalog_diagnose(catalog_id=None):
    """Ask Meta what this access token can actually see, step by step. Never includes the token."""
    s = get_settings(); out = []
    def add(ok, title, detail=''): out.append({'ok': bool(ok), 'title': title, 'detail': str(detail)[:600]})
    def probe(title, path, show):
        try: r = graph(path)
        except ValueError as e: add(False, title, e); return None
        add(True, title, show(r)); return r
    def cats(r): return ', '.join(f"{x.get('id')} ({x.get('name', '')}, {x.get('product_count', '?')} products)" for x in r.get('data') or []) or 'none'
    if not s.get('token'): add(False, 'Access token', 'No access token is saved. Add it in Settings on your first number.'); return out
    d = {}
    try: d = graph('debug_token?input_token=' + urllib.parse.quote(s['token'], safe='')).get('data') or {}
    except ValueError as e: add(False, 'Access token', e)
    else:
        limited = '; '.join(f"{g.get('scope')}: {', '.join(str(x) for x in g.get('target_ids') or []) or 'everything'}" for g in d.get('granular_scopes') or [])
        add(d.get('is_valid', True) is not False and 'catalog_management' in (d.get('scopes') or []), 'Access token',
            f"{d.get('type', 'token')}{' ' + str(d['user_id']) if d.get('user_id') else ''} for app {d.get('app_id', '?')}. Permissions: {', '.join(d.get('scopes') or []) or 'none listed'}." + (f' Limited to: {limited}.' if limited else '') + ('' if 'catalog_management' in (d.get('scopes') or []) else ' catalog_management is missing.'))
    user = str(d.get('user_id') or '')
    if user.isdigit():
        probe('Catalogues given to the system user', user + '/assigned_product_catalogs?fields=id,name,product_count&limit=25', cats)
        try: biz = str((graph(user + '?fields=id,business').get('business') or {}).get('id') or '')      # not every system user exposes its business: stay quiet when it does not
        except ValueError: biz = ''
        if biz.isdigit(): probe('Catalogues owned by that business', biz + '/owned_product_catalogs?fields=id,name,product_count&limit=25', cats)
    if s.get('waba', '').isdigit(): probe('Lookup through the WhatsApp account saved in Settings (' + s['waba'] + ')', s['waba'] + '/product_catalogs?fields=id,name', cats)
    if s.get('phone_id', '').isdigit(): probe('Catalogue shown on this number', s['phone_id'] + '/whatsapp_commerce_settings',
        lambda r: ', '.join(f"{'shown to customers' if x.get('is_catalog_visible') else 'hidden from customers'}; shopping cart {'on' if x.get('is_cart_enabled') else 'off'}" for x in r.get('data') or []) or 'no settings returned')
    cid = str(catalog_id or s.get('catalog_id') or '').strip()
    if cid.isdigit():
        probe('Catalogue ' + cid, cid + '?fields=id,name,product_count', lambda r: f"{r.get('name', '')}, {r.get('product_count', '?')} products")
        probe('Products in catalogue ' + cid, cid + '/products?fields=retailer_id,name&limit=3', lambda r: ', '.join(str(x.get('name') or x.get('retailer_id')) for x in r.get('data') or []) or 'none')
    return out

def catalog_state():
    s = get_settings()
    with connect() as c:
        rows = c.execute('SELECT retailer_id,name,price,image,availability,visibility FROM catalog_items ORDER BY pos').fetchall()
        lists = []
        for r in c.execute('SELECT id,name,thumb,items FROM product_lists ORDER BY name COLLATE NOCASE'):
            try: ids = json.loads(r['items'] or '[]')
            except ValueError: ids = []
            lists.append({'id': r['id'], 'name': r['name'], 'thumb': r['thumb'] or '', 'items': ids})
    return {'info': {'id': s.get('catalog_id', ''), 'name': s.get('catalog_name', ''), 'synced': s.get('catalog_synced', ''), 'source': s.get('catalog_source', '') or ('meta' if rows else ''), 'count': len(rows), 'ready': bool(s.get('token')) and bool(s.get('waba') or s.get('catalog_id'))},
            'items': [{'id': r['retailer_id'], 'name': r['name'], 'price': r['price'], 'img': bool(r['image']), 'stock': r['availability'], 'visible': r['visibility']} for r in rows],
            'lists': lists}

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None

def _public_address(host, port):
    for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(info[4][0].split('%')[0]).is_global: raise ValueError('blocked address')

def fetch_picture(url):
    """Download one product picture. Only public web addresses, only pictures, never more than 3 MB."""
    opener = urllib.request.build_opener(_NoRedirect)
    for _ in range(4):
        u = urllib.parse.urlparse(url)
        if u.scheme not in ('http', 'https') or not u.hostname: raise ValueError('not a web address')
        _public_address(u.hostname, u.port or (443 if u.scheme == 'https' else 80))
        try:
            with opener.open(urllib.request.Request(url, headers={'User-Agent': 'Verdant'}), timeout=15) as r: data = r.read(3_000_001)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get('Location'):
                url = urllib.parse.urljoin(url, e.headers['Location']); continue
            raise
        if len(data) > 3_000_000: raise ValueError('picture too large')
        return data
    raise ValueError('too many redirects')

def picture_type(data):
    if data[:3] == b'\xff\xd8\xff': return 'image/jpeg'
    if data[:8] == b'\x89PNG\r\n\x1a\n': return 'image/png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP': return 'image/webp'
    if data[:6] in (b'GIF87a', b'GIF89a'): return 'image/gif'
    return None

_pic_fail = {}   # address -> when it last failed, so a dead picture is not requested again and again

def catalog_picture(retailer_id):
    """(bytes, mime) of a catalogue picture, fetched once and kept on this computer. None when unavailable."""
    with connect() as c: row = c.execute('SELECT image FROM catalog_items WHERE retailer_id=?', (retailer_id,)).fetchone()
    if not row or not row['image']: return None
    f = _img_dir() / (_img_key(row['image']) + '.img')
    if f.is_file(): data = f.read_bytes()
    else:
        if time.time() - _pic_fail.get(row['image'], 0) < 600: return None
        try: data = fetch_picture(row['image'])
        except Exception: data = b''
        if not picture_type(data):
            _pic_fail[row['image']] = time.time(); return None
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(data)
    mime = picture_type(data)
    return (data, mime) if mime else None

def product_list_save(p):
    name = clean_list_name(p.get('name'))
    if not name: raise ValueError('Give the product list a name, for example Bread or Weekend offers.')
    raw = p.get('items')
    ids = []
    for x in (raw if isinstance(raw, list) else re.split(r'[,\n]', str(raw or ''))):
        x = str(x).strip()[:100]
        if x and x not in ids: ids.append(x)
    if not ids: raise ValueError('Choose at least one product first.')
    if len(ids) > CAT_MAX_PICK: raise ValueError(f'A product list can show at most {CAT_MAX_PICK} products.')
    thumb = str(p.get('thumb') or '').strip()[:100]
    if thumb not in ids: thumb = ids[0]
    key = _plain(name).strip()
    with LOCK, connect() as c:
        same = next((r['id'] for r in c.execute('SELECT id,name FROM product_lists') if _plain(r['name']).strip() == key), None)
        if same: c.execute('UPDATE product_lists SET name=?,thumb=?,items=? WHERE id=?', (name, thumb, json.dumps(ids), same)); pid = same
        else: pid = c.execute('INSERT INTO product_lists(name,thumb,items,created) VALUES(?,?,?,?)', (name, thumb, json.dumps(ids), now())).lastrowid
    log(f'product list saved: {name} ({len(ids)} products)')
    return {'ok': True, 'id': pid, 'name': name, 'updated': bool(same)}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def respond(self,value,status=200,content_type='application/json',cookie=None,cache='no-store',headers=None):
        raw=json.dumps(value).encode() if content_type=='application/json' else value.encode() if isinstance(value,str) else value
        self.send_response(status)
        self.send_header('Content-Type',content_type); self.send_header('Content-Length',str(len(raw)))
        self.send_header('Cache-Control',cache); self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        if cookie: self.send_header('Set-Cookie',cookie)
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(raw)
    def authenticated(self):
        from http.cookies import SimpleCookie
        cookie=SimpleCookie(self.headers.get('Cookie',''))
        return 'session' in cookie and cookie['session'].value in SESSIONS
    def sender_db(self):
        from urllib.parse import urlparse,parse_qs
        return sender_path(self.headers.get('X-Sender') or parse_qs(urlparse(self.path).query).get('s',[''])[0])
    def do_GET(self):
        try: self._get()
        finally: CTX.db = None
    def _get(self):
        from urllib.parse import urlparse,parse_qs
        u=urlparse(self.path)
        if u.path=='/webhook':
            q=parse_qs(u.query); s=get_settings()
            given=q.get('hub.verify_token',[''])[0]
            if given and any(hmac.compare_digest(given.encode(),x.encode()) for x in webhook_values('verify_token')) and q.get('hub.mode',[''])[0]=='subscribe':
                log('webhook verification request accepted')
                return self.respond(q.get('hub.challenge',[''])[0],content_type='text/plain')
            log('webhook verification request REJECTED: verify token missing or different from Settings')
            return self.respond({'error':'Invalid verification'},403)
        if u.path=='/api/session': return self.respond({'authenticated':self.authenticated(),'setup':not bool(get_settings().get('password'))})
        if u.path.startswith('/l/'): return self.click(u.path[3:])
        if u.path.startswith('/api/'):
            if not self.authenticated(): return self.respond({'error':'Please sign in'},401)
            CTX.db = self.sender_db()
            if u.path=='/api/state':
                s=get_settings()
                with connect() as c:
                    data={t:[dict(r) for r in c.execute('SELECT * FROM '+t+' ORDER BY id DESC')] for t in ['contacts','campaigns','deliveries']}
                    replies={r['phone']:r['m'] for r in c.execute("SELECT phone,MAX(created) m FROM messages WHERE direction='in' GROUP BY phone")}
                    for x in data['contacts']: x['status']=contact_status(x); x['last_reply']=replies.get(x['phone'])
                    data['lists']=lists_overview(c); memberships={}
                    for r in c.execute('SELECT list_id,contact_id FROM list_members'): memberships.setdefault(r['contact_id'],[]).append(r['list_id'])
                    for x in data['contacts']: x['lists']=sorted(memberships.get(x['id'],[]))
                data['settings']={k:v for k,v in s.items() if k not in ('token','app_secret','verify_token','password','salt','ga4_key')}
                data['unread']=unread_count(); data['senders']=senders_overview()
                with use_db(None): data['settings']['timezone']=get_settings().get('timezone') or 'Europe/Tirane'
                data['countries']=[[k,v[0],v[1]] for k,v in sorted(COUNTRIES.items(),key=lambda kv:kv[1][0])]
                data['settings']['has_token']=bool(s.get('token')); data['settings']['has_ga4_key']=bool(s.get('ga4_key'))
                with connect() as c: data['settings']['catalog_count']=c.execute('SELECT COUNT(*) FROM catalog_items').fetchone()[0]
                data['settings']['has_webhook']=bool(s.get('app_secret') and s.get('verify_token'))
                data['limit']=limit_state(sync=False)
                with connect() as c: data['scores']=limit.scores(c,datetime.now(timezone.utc),limit.resolve_cap(s)[0],limit_audience)
                return self.respond(data)
            if u.path=='/api/conversations':
                # ?light=1 is the quick check other pages make for the unread badge: no list needed.
                light=parse_qs(u.query).get('light',[''])[0]=='1'
                return self.respond({'conversations':[] if light else conversations(),'unread':unread_count(),'senders':senders_overview()})
            if u.path=='/api/usage': return self.respond(usage())
            if u.path=='/api/limit': return self.respond(limit_state())
            if u.path=='/api/limit/detail': return self.respond(limit_state(detail=True))
            if u.path=='/api/blocked':
                with connect() as c: return self.respond(limit.blocked(c))
            if u.path=='/api/imports':
                with connect() as c: return self.respond({'runs':imports_overview(c)})
            if u.path=='/api/import-run':
                try:
                    with connect() as c: return self.respond(import_run_detail(c,int(parse_qs(u.query).get('id',[''])[0] or 0)))
                except ValueError as e: return self.respond({'error':str(e)},400)
            if u.path=='/api/report/clicks': return self.respond(insights_state(refresh=True))
            if u.path=='/api/report/spend': return self.respond(spend_state(refresh=True,force=parse_qs(u.query).get('force',[''])[0]=='1'))
            if u.path=='/api/report/ga4': return self.respond(ga4_state(refresh=True,force=parse_qs(u.query).get('force',[''])[0]=='1'))
            if u.path in ('/api/report','/api/report/campaign','/api/report/messages','/api/report/replies','/api/report/export'): return self.report(u)
            if u.path=='/api/thread':
                try: phone=chat_phone(parse_qs(u.query).get('phone',[''])[0])
                except Exception: return self.respond({'error':'Unknown conversation'},400)
                return self.respond(thread(phone))
            if u.path=='/api/media/file':
                try: info=media_info(parse_qs(u.query).get('id',[''])[0])
                except ValueError: return self.respond({'error':'Not found'},404)
                if info['kind']!='IMAGE': return self.respond({'error':'Not found'},404)
                return self.respond(media_bytes(info),content_type=info['mime'])
            if u.path=='/api/catalog': return self.respond(catalog_state())
            if u.path=='/api/catalog/image':
                pic=catalog_picture(parse_qs(u.query).get('id',[''])[0])
                if not pic: return self.respond({'error':'Not found'},404,cache='private, max-age=300')
                return self.respond(pic[0],content_type=pic[1],cache='private, max-age=86400')
            return self.respond({'error':'Not found'},404)
        files={'/':'index.html','/app.js':'app.js','/reports.js':'reports.js','/limit.js':'limit.js','/dropdown.js':'dropdown.js','/style.css':'style.css','/theme.js':'theme.js','/pink.js':'pink.js','/birthday.js':'birthday.js','/birthday.css':'birthday.css','/mobile.css':'mobile.css','/mobile.js':'mobile.js','/verdant.svg':'verdant.svg','/fonts/pink-regular.woff':'fonts/pink-Regular.woff','/fonts/pink-medium.woff':'fonts/pink-Medium.woff','/fonts/pink-bold.woff':'fonts/pink-Bold.woff','/cursors/pink-paw.png':'cursors/pink-paw.png','/cursors/pink-paw-2x.png':'cursors/pink-paw-2x.png','/cursors/pink-paw-hover.png':'cursors/pink-paw-hover.png','/cursors/pink-paw-hover-2x.png':'cursors/pink-paw-hover-2x.png','/logo.svg':'logo.svg','/onboarding.js':'onboarding.js','/onboarding.css':'onboarding.css'}
        if u.path not in files: return self.respond({'error':'Not found'},404)
        f=ROOT/'public'/files[u.path]
        return self.respond(f.read_bytes(),content_type={'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8','woff':'font/woff','png':'image/png','svg':'image/svg+xml'}[f.suffix[1:]])
    def click(self,code):
        """Someone opened a counted link: count it (unless it looks like a program, not a person) and send them on."""
        gone=lambda: self.respond('This link is no longer available.',404,content_type='text/plain; charset=utf-8')
        if not re.fullmatch(r'[A-Za-z0-9_-]{6,24}',code): return gone()
        agent=(self.headers.get('User-Agent') or '')[:200]; url=None
        for path in all_paths():
            with use_db(path), LOCK, connect() as c:
                row=c.execute('SELECT id,url,campaign,phone FROM links WHERE code=?',(code,)).fetchone()
                if not row: continue
                bot=reports.looks_like_bot(agent)
                again=c.execute('SELECT 1 FROM link_clicks WHERE link=? AND bot=? AND at>?',(row['id'],1 if bot else 0,(datetime.now(timezone.utc)-timedelta(seconds=5)).isoformat())).fetchone()
                if not again: c.execute('INSERT INTO link_clicks(link,at,bot,agent) VALUES(?,?,?,?)',(row['id'],now(),1 if bot else 0,agent))
                url=row['url']
                log(f"link opened by {mask(row['phone'])} (campaign {row['campaign']})"+(' - looks like a program, not counted' if bot else ''))
            break
        if not url or not re.match(r'^https?://',url,re.I): return gone()
        return self.respond('',302,content_type='text/plain; charset=utf-8',headers={'Location':urllib.parse.quote(url,safe="%:/?#[]@!$&'()*+,;=-._~"),'Referrer-Policy':'no-referrer'})
    def report(self,u):
        from urllib.parse import parse_qs
        q=parse_qs(u.query); g=lambda k:(q.get(k) or [''])[0].strip()
        try:
            flt={'tests':g('tests')=='1','campaign':int(g('campaign')) if g('campaign').isdigit() else None,'list':int(g('list')) if g('list').isdigit() else None}
            with connect() as c: first=c.execute('SELECT MIN(created) FROM deliveries').fetchone()[0]
            per=reports.period({'days':g('days'),'from':g('from'),'to':g('to')},TZ,first)
            if u.path=='/api/report':
                with connect() as c: return self.respond(reports.build(c,per,flt,TZ))
            if u.path=='/api/report/campaign':
                with connect() as c: return self.respond(reports.campaign_report(c,int(g('id') or 0),TZ))
            if u.path=='/api/report/messages':
                with connect() as c: return self.respond(reports.messages_page(c,per,flt,g('page') or 1,g('size') or 25,g('q'),g('status') or 'all',g('campaign')))
            if u.path=='/api/report/replies':
                with connect() as c: return self.respond(reports.replies_page(c,per,flt,g('page') or 1,g('size') or 25,g('q'),g('campaign')))
            fmt,kind=g('format'),g('kind')
            if fmt not in ('xlsx','pdf') or kind not in ('visual','data'): raise ValueError('Choose Excel or PDF, with visuals or data only.')
            with connect() as c:
                rep=reports.build(c,per,flt,TZ)
                camp=reports.campaign_report(c,flt['campaign'],TZ) if flt['campaign'] else None
                rows=reports.all_rows_for_export(c,per,flt) if kind=='data' or fmt=='xlsx' else []
                replies=reports.reply_rows(c,per,flt,flt['campaign']) if fmt=='xlsx' else None
            name=get_settings().get('business_name') or 'Verdant'
            data=reports_export.make(fmt,kind,rep,rows,camp,name,TZ,replies)
            label=f"{per['from']}_to_{per['to']}" if per['key']!='all' else 'all-time'
            filename=f"verdant-report-{label}-{'visual' if kind=='visual' else 'data'}.{fmt}"
            ctype='application/pdf' if fmt=='pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            log(f'report exported: {fmt} ({kind}), {per["from"]} to {per["to"]}')
            return self.respond(data,content_type=ctype,headers={'Content-Disposition':f'attachment; filename="{filename}"'})
        except ValueError as e: return self.respond({'error':str(e)},400)
    def do_POST(self):
        try:
            size=int(self.headers.get('Content-Length','0'))
            if self.path=='/api/media' and not self.authenticated(): return self.respond({'error':'Please sign in'},401)
            if size>(24_000_000 if self.path=='/api/media' else 7_000_000): return self.respond({'error':'Request too large'},413)
            raw=self.rfile.read(size)
            if self.path=='/webhook': return self.webhook(raw)
            from urllib.parse import urlparse
            origin=self.headers.get('Origin')
            if origin and urlparse(origin).netloc!=self.headers.get('Host'): return self.respond({'error':'Origin rejected'},403)
            if self.headers.get('Content-Type','').split(';')[0]!='application/json': return self.respond({'error':'JSON required'},415)
            p=json.loads(raw or b'{}')
            if self.path=='/api/login':
                if login_blocked():
                    log('login refused: too many incorrect passwords recently')
                    return self.respond({'error':'Too many incorrect passwords. Wait 10 minutes and try again.'},429)
                wrong=False
                with LOCK:
                    s=get_settings(); password=str(p.get('password',''))
                    if not s.get('password'):
                        if len(password)<12: raise ValueError('Choose a password with at least 12 characters.')
                        salt=secrets.token_hex(16)
                        settings_save({'salt':salt,'password':hashlib.scrypt(password.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex()})
                    else:
                        digest=hashlib.scrypt(password.encode(),salt=s['salt'].encode(),n=16384,r=8,p=1).hex()
                        wrong=not hmac.compare_digest(digest,s['password'])
                if wrong:
                    # Delay outside the lock, so wrong guesses cannot stall the sender or other pages.
                    _failed_logins.append(time.time()); log('incorrect password attempt')
                    time.sleep(1); return self.respond({'error':'Incorrect password'},401)
                _failed_logins.clear()
                token=secrets.token_urlsafe(32); SESSIONS.add(token)
                secure='; Secure' if self.headers.get('X-Forwarded-Proto','')=='https' else ''
                return self.respond({'ok':True},cookie='session='+token+'; HttpOnly; SameSite=Strict; Path=/'+secure)
            if not self.authenticated(): return self.respond({'error':'Please sign in'},401)
            with use_db(self.sender_db()): result=self.action(p)
            self.respond(result or {'ok':True})
        except (ValueError,KeyError,TypeError) as e: self.respond({'error':str(e)},400)
        except Exception as e:
            log(f'request error on {self.path}: {type(e).__name__}: {e}')
            self.respond({'error':'Could not complete this request. Check the file format or connection and try again.'},500)
    def action(self,p):
        if self.path=='/api/import/preview': return parse_import(p)
        if self.path=='/api/import':
            result=parse_import(p)
            with LOCK,connect() as c:
                was_waiting={r['phone'] for r in result['contacts'] if c.execute('SELECT 1 FROM contacts WHERE phone=?',(r['phone'],)).fetchone()}
                before=c.total_changes
                c.executemany("INSERT INTO contacts(name,phone,tag,consent,created,source,status_changed) VALUES(?,?,?,?,?,'import',?) ON CONFLICT(phone) DO UPDATE SET consent=1,tag=excluded.tag,status_changed=excluded.status_changed,name=CASE WHEN contacts.name='' THEN excluded.name ELSE contacts.name END WHERE contacts.consent=0 AND contacts.unsubscribed=0",[(r['name'],r['phone'],r['tag'],1,now(),now()) for r in result['contacts']])
                result['imported']=c.total_changes-before
                # Lists named in the file's group column, plus the one chosen on the import page.
                everyone=clean_list_name(p.get('list'))
                used=[]
                for r in result['contacts']:
                    row=c.execute('SELECT id FROM contacts WHERE phone=?',(r['phone'],)).fetchone()
                    if not row: continue
                    for name in r['lists']+([everyone] if everyone else []):
                        lid,real=ensure_list(c,name); add_members(c,lid,[row['id']])
                        if real not in used: used.append(real)
                # Duplicates the user ticked to update: new name (only if the file has one) and the same lists. Consent never changes.
                want={int(x) for x in (p.get('update') or []) if str(x).lstrip('-').isdigit()}
                updated=0
                for d in result['duplicate_rows']:
                    d['outcome']='skipped'
                    if d['row'] not in want or not d['can_update']: continue
                    row=c.execute('SELECT id,name,unsubscribed FROM contacts WHERE phone=?',(d['phone'],)).fetchone()
                    if not row or row['unsubscribed']: continue
                    d['outcome']='unchanged'
                    changed=False
                    if d['name'] and d['name']!=row['name']:
                        c.execute('UPDATE contacts SET name=? WHERE id=?',(d['name'],row['id'])); changed=True
                    for name in d['lists']+([everyone] if everyone else []):
                        lid,real=ensure_list(c,name)
                        if add_members(c,lid,[row['id']]):
                            changed=True
                            if real not in used: used.append(real)
                    updated+=1 if changed else 0
                    if changed: d['outcome']='updated'
                result['updated']=updated; result['skipped']=result['duplicates']-updated
                result['lists']=used
                result['run']=save_import_run(c,p,result,everyone,used,was_waiting)
            return {k:v for k,v in result.items() if k not in ('contacts','duplicate_rows')}
        if self.path=='/api/contact':
            with connect() as c: c.execute('UPDATE contacts SET unsubscribed=1 WHERE id=?',(p['id'],))
        elif self.path=='/api/senders':
            name=str(p.get('name','')).strip()[:60]
            if not name: raise ValueError('Give this number a name, for example Beta.')
            for k,label in (('phone_id','Phone Number ID'),('waba','WhatsApp Business Account ID')):
                if not str(p.get(k,'')).strip().isdigit(): raise ValueError(label+' must contain only digits.')
            with LOCK, use_db(None):
                reg=registry(); base=re.sub(r'[^a-z0-9]+','-',_plain(name)).strip('-') or 'sender'
                sid=base; n=2
                while sid=='main' or any(r['id']==sid for r in reg): sid=f'{base}-{n}'; n+=1
                reg.append({'id':sid,'name':name}); settings_save({'senders':json.dumps(reg)})
            with use_db(DB.parent/f'sender-{sid}.db'):
                init(); settings_save({'phone_id':str(p['phone_id']).strip(),'waba':str(p['waba']).strip(),'business_name':name,'verified':'no'})
            log(f'new sending number added: {name}')
            return {'ok':True,'id':sid}
        elif self.path=='/api/senders/update':
            sid=str(p.get('id','')).strip()
            name=str(p.get('name','')).strip()[:60]
            if not name: raise ValueError('Give this number a name, for example Beta.')
            with LOCK, use_db(None):
                reg=registry()
                if sid!='main' and not any(r['id']==sid for r in reg): raise ValueError('That sending number no longer exists.')
                # Names must stay distinct, otherwise two entries in “Sending as” look identical.
                for other in senders_overview():
                    if other['id']!=sid and _plain(other['name']).strip()==_plain(name).strip(): raise ValueError('Another number already uses that name.')
                ids={}
                if sid!='main':
                    for k,label in (('phone_id','Phone Number ID'),('waba','WhatsApp Business Account ID')):
                        if p.get(k) is None: continue
                        v=str(p.get(k)).strip()
                        if not v.isdigit(): raise ValueError(label+' must contain only digits.')
                        ids[k]=v
                    if 'phone_id' in ids:
                        for other in [{'id':'main'}]+reg:
                            if other['id']==sid: continue
                            with use_db(sender_path(other['id'])):
                                if get_settings().get('phone_id')==ids['phone_id']: raise ValueError('Another number already uses that Phone Number ID.')
                    for r in reg:
                        if r['id']==sid: r['name']=name
                    settings_save({'senders':json.dumps(reg)})
            with use_db(sender_path(sid)):
                s=get_settings()
                changed={k:v for k,v in ids.items() if s.get(k,'')!=v}
                vals={'business_name':name}; vals.update(changed)
                if changed: vals['verified']='no'     # new IDs must be checked with Meta again
                settings_save(vals)
            log(f'sending number renamed: {name}'+(' (IDs changed)' if changed else ''))
            return {'ok':True,'reverify':bool(changed)}
        elif self.path=='/api/list/create':
            name=list_name(p.get('name'))
            with LOCK,connect() as c:
                if find_list(c,name): raise ValueError('A list with that name already exists.')
                lid=c.execute('INSERT INTO lists(name,created) VALUES(?,?)',(name,now())).lastrowid
                added=add_members(c,lid,member_ids(c,p['contact_ids'])) if p.get('contact_ids') else 0
            log(f'list created: {name} ({added} people)')
            return {'ok':True,'id':lid,'name':name,'added':added}
        elif self.path=='/api/list/add':
            with LOCK,connect() as c:
                if p.get('id') not in (None,''):
                    row=c.execute('SELECT id,name FROM lists WHERE id=?',(p['id'],)).fetchone()
                    if not row: raise ValueError('That list no longer exists.')
                    lid,name=row['id'],row['name']
                else: lid,name=ensure_list(c,list_name(p.get('name')))
                added=add_members(c,lid,member_ids(c,p.get('contact_ids')))
            log(f'{added} people added to list: {name}')
            return {'ok':True,'id':lid,'name':name,'added':added}
        elif self.path=='/api/list/remove':
            with LOCK,connect() as c:
                row=c.execute('SELECT id,name FROM lists WHERE id=?',(p.get('id'),)).fetchone()
                if not row: raise ValueError('That list no longer exists.')
                ids=member_ids(c,p.get('contact_ids')); before=c.total_changes
                c.executemany('DELETE FROM list_members WHERE list_id=? AND contact_id=?',[(row['id'],i) for i in ids])
                removed=c.total_changes-before
            log(f"{removed} people removed from list: {row['name']}")
            return {'ok':True,'removed':removed}
        elif self.path=='/api/list/update':
            name=list_name(p.get('name'))
            with LOCK,connect() as c:
                row=c.execute('SELECT id,name FROM lists WHERE id=?',(p.get('id'),)).fetchone()
                if not row: raise ValueError('That list no longer exists.')
                other=find_list(c,name)
                if other and other['id']!=row['id']: raise ValueError('A list with that name already exists.')
                c.execute('UPDATE lists SET name=? WHERE id=?',(name,row['id']))
                if p.get('auto') is True: c.execute("INSERT OR REPLACE INTO settings VALUES('auto_list',?)",(str(row['id']),))
                elif p.get('auto') is False and auto_list_id(c)==row['id']: c.execute("DELETE FROM settings WHERE key='auto_list'")
            log(f'list saved: {name}')
            return {'ok':True}
        elif self.path=='/api/limit/set':
            v=str(p.get('cap') or '').strip()
            if v and (not v.isdigit() or not 1<=int(v)<=1_000_000): raise ValueError('Enter the limit as a whole number, for example 250.')
            if v: settings_save({'limit_cap':v})
            else:
                with LOCK,connect() as c: c.execute("DELETE FROM settings WHERE key='limit_cap'")
            return limit_state()
        elif self.path=='/api/blocked/xlsx':
            with connect() as c: people=limit.blocked(c)['people']
            ids=p.get('ids')
            if isinstance(ids,list):
                want={int(x) for x in ids if str(x).isdigit()}; people=[x for x in people if x['contact_id'] in want]
            if not people: raise ValueError('Choose at least one person to export.')
            return {'filename':'blocked-by-limit-%s.xlsx'%datetime.now(TZ).strftime('%Y-%m-%d-%H%M'),'data':base64.b64encode(limit.blocked_xlsx(people)).decode()}
        elif self.path=='/api/list/delete-preview':
            with connect() as c: return list_delete_preview(c,p.get('id'))
        elif self.path=='/api/list/delete':
            people=p.get('people','keep')
            if people not in ('keep','delete'): raise ValueError('Choose what happens to the people in this list.')
            shared=p.get('shared_delete') or []
            if not isinstance(shared,list): raise ValueError('Choose what happens to the people in this list.')
            with LOCK,connect() as c:
                row=c.execute('SELECT id,name FROM lists WHERE id=?',(p.get('id'),)).fetchone()
                if not row: raise ValueError('That list no longer exists.')
                used=c.execute("SELECT name FROM campaigns WHERE status='scheduled' AND tag=?",('list:%d'%row['id'],)).fetchone()
                if used: raise ValueError(f"“{used['name']}” is scheduled to send to this list. Cancel that campaign first.")
                out=list_delete_apply(c,row,people,shared)
            log(f"list deleted: {row['name']} ({out['deleted']} people deleted from Verdant, messages untouched; {out['kept']} kept"+(f", {out['kept_opted_out']} opted-out kept so they are never messaged" if out['kept_opted_out'] else '')+')')
            return {'ok':True,**out}
        elif self.path=='/api/contact/status':
            st=p.get('status')
            if st not in ('opted_in','pending','opted_out'): raise ValueError('Unknown status.')
            with LOCK,connect() as c:
                row=c.execute('SELECT phone FROM contacts WHERE id=?',(p.get('id'),)).fetchone()
                if not row: raise ValueError('Contact not found.')
                if st=='opted_out': c.execute('UPDATE contacts SET unsubscribed=1,status_changed=? WHERE id=?',(now(),p['id']))
                else: c.execute('UPDATE contacts SET consent=?,unsubscribed=0,status_changed=? WHERE id=?',(1 if st=='opted_in' else 0,now(),p['id']))
            log(f"contact {mask(row['phone'])} marked {st.replace('_',' ')}")
        elif self.path=='/api/report/clicks/enable':
            insights_enable(); return self.respond(insights_state())
        elif self.path=='/api/report/ga4/connect':
            ga4_connect(p); return self.respond(ga4_state())
        elif self.path=='/api/report/ga4/disconnect':
            ga4_disconnect(); return self.respond(ga4_state())
        elif self.path=='/api/settings':
            allowed=('phone_id','waba','version','token','app_secret','verify_token','business_name','app_id','public_base','default_country','intl_numbers')
            if p.get('timezone'):
                try: ZoneInfo(str(p['timezone']))
                except Exception: raise ValueError('Choose a time zone from the list.')
                with use_db(None): settings_save({'timezone':str(p['timezone'])})
                set_timezone(str(p['timezone']))
            if p.get('intl_numbers') not in (None,'yes','no') or p.get('default_country','AL') not in COUNTRIES: raise ValueError('Choose a country from the list.')
            updates={k:str(p[k]).strip() for k in allowed if k in p and (p[k] or k in ('business_name','public_base'))}
            if 'public_base' in updates: updates['public_base']=clean_public_base(updates['public_base'])
            for key in ('phone_id','waba','app_id'):
                if key in updates and not updates[key].isdigit(): raise ValueError('Meta IDs must contain only digits.')
            if any(k in updates for k in ('phone_id','waba','version','token')): updates['verified']='no'
            settings_save(updates)
        elif self.path=='/api/connect':
            s=get_settings()
            if not s.get('phone_id','').isdigit(): raise ValueError('Enter your Phone Number ID first.')
            r=graph(s['phone_id']+'?fields=display_phone_number,verified_name')
            templates()
            settings_save({'verified':'yes','display_phone':r.get('display_phone_number',''),'business_name':r.get('verified_name','Your business')})
            return {'ok':True}
        elif self.path=='/api/catalog/sync': return catalog_sync(p.get('catalog_id'))
        elif self.path=='/api/catalog/diagnose': return {'lines':catalog_diagnose(p.get('catalog_id'))}
        elif self.path=='/api/catalog/import': return catalog_import(p)
        elif self.path=='/api/catalog/forget':
            with LOCK,connect() as c: c.execute('DELETE FROM catalog_items')
            settings_save({'catalog_id':'','catalog_name':'','catalog_synced':'','catalog_source':''})
            _prune_pictures()
            return {'ok':True}
        elif self.path=='/api/product-list/save': return product_list_save(p)
        elif self.path=='/api/product-list/delete':
            with LOCK,connect() as c:
                row=c.execute('SELECT name FROM product_lists WHERE id=?',(p.get('id'),)).fetchone()
                if not row: raise ValueError('That product list no longer exists.')
                c.execute('DELETE FROM product_lists WHERE id=?',(p['id'],))
            log(f'product list deleted: {row["name"]}')
            return {'ok':True}
        elif self.path=='/api/templates': return {'templates':templates()}
        elif self.path=='/api/media':
            try: raw_file=base64.b64decode(p.get('data',''),validate=True)
            except Exception: raise ValueError('That file could not be read.')
            return media_save(p.get('filename'),raw_file)
        elif self.path=='/api/template/create':
            s=get_settings()
            if not s.get('waba','').isdigit(): raise ValueError('Add your WhatsApp Business Account ID in Settings first.')
            if not s.get('token'): raise ValueError('Add your access token in Settings first.')
            header=p.get('header') or {}
            sample=str(header.get('format') or '').upper() in ('IMAGE','VIDEO','DOCUMENT')
            if sample:
                info=media_info(header.get('media'))
                if info['kind']!=str(header['format']).upper(): raise ValueError('The sample file must be a '+str(header['format']).lower()+'.')
            tpl.build_create(p,'check')                     # explain any mistake before touching Meta
            payload=tpl.build_create(p,meta_sample_handle(header['media']) if sample else None)
            r=graph(s['waba']+'/message_templates',payload)
            log(f"template {payload['name']} ({payload['language']}) submitted to Meta: {r.get('status','PENDING')}")
            return {'id':r.get('id'),'status':r.get('status','PENDING'),'category':r.get('category',payload['category'])}
        elif self.path=='/api/campaign':
            vals=campaign_prepare(p)
            with connect() as c:
                c.execute('INSERT INTO campaigns(name,kind,body,template,language,tag,repeat,next_run,status,created,params,track) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(*vals[:9],now(),vals[9],vals[10]))
        elif self.path=='/api/campaign/update':
            vals=campaign_prepare(p)
            with LOCK,connect() as c:
                row=c.execute('SELECT id,status FROM campaigns WHERE id=?',(p.get('id'),)).fetchone()
                if not row: raise ValueError('That campaign no longer exists.')
                if row['status'] not in ('draft','scheduled','missed'): raise ValueError('This campaign has already started or finished, so it can’t be edited. Copy it into a new campaign instead.')
                if c.execute("SELECT 1 FROM deliveries WHERE campaign=? AND status IN ('queued','sending') LIMIT 1",(row['id'],)).fetchone(): raise ValueError('This campaign is sending right now, so it can’t be edited. Cancel it, or wait until it finishes.')
                c.execute('UPDATE campaigns SET name=?,kind=?,body=?,template=?,language=?,tag=?,repeat=?,next_run=?,status=?,params=?,track=? WHERE id=?',(*vals[:9],vals[9],vals[10],row['id']))
            log(f'campaign edited: {vals[0]} ({vals[8]})')
        elif self.path=='/api/campaign/delete':
            with LOCK,connect() as c:
                row=c.execute('SELECT id,name,status FROM campaigns WHERE id=?',(p.get('id'),)).fetchone()
                if not row: raise ValueError('That campaign no longer exists.')
                if row['status']!='draft': raise ValueError('Only drafts can be deleted. Cancel a scheduled campaign instead; sent campaigns stay in your reports.')
                c.execute('DELETE FROM campaigns WHERE id=?',(row['id'],))
            log(f"draft deleted: {row['name']}")
        elif self.path=='/api/campaign/retry':
            if get_settings().get('verified')!='yes': raise ValueError('Connect and verify WhatsApp in Settings first.')
            with LOCK,connect() as c:
                row=c.execute('SELECT id,name,status FROM campaigns WHERE id=?',(p.get('id'),)).fetchone()
                if not row: raise ValueError('That campaign no longer exists.')
                if row['status']!='interrupted': raise ValueError('Only a campaign that was cut off while sending can be retried.')
                ids=retry_ids(c,row['id'])
                if not ids: raise ValueError('Everyone has already been sent this message, so there is nothing to retry.')
                for i in range(0,len(ids),500):
                    chunk=ids[i:i+500]
                    c.execute(f"UPDATE deliveries SET status='queued',error='',message_id=NULL WHERE id IN ({','.join('?'*len(chunk))})",chunk)
                c.execute("UPDATE campaigns SET status='active' WHERE id=?",(row['id'],))
            log(f"campaign retried for {len(ids)} people not yet sent: {row['name']}")
            return {'ok':True,'retrying':len(ids)}
        elif self.path=='/api/campaign/cancel':
            with LOCK,connect() as c:
                row=c.execute('SELECT id,name,status FROM campaigns WHERE id=?',(p.get('id'),)).fetchone()
                if not row: raise ValueError('That campaign no longer exists.')
                if row['status'] not in ('draft','scheduled','active','missed','interrupted'): raise ValueError('This campaign is already finished, so there is nothing left to cancel.')
                c.execute("UPDATE campaigns SET status='cancelled' WHERE id=?",(row['id'],))
                c.execute("UPDATE deliveries SET status='cancelled' WHERE campaign=? AND status='queued'",(row['id'],))
            log(f"campaign cancelled: {row['name']}")
        elif self.path=='/api/contact/add': return contact_add(p)
        elif self.path=='/api/test/send':
            s=get_settings()
            if s.get('verified')!='yes': raise ValueError('Connect WhatsApp first.')
            phone=normalize_phone(p.get('phone'))
            with connect() as c:
                contact=c.execute('SELECT * FROM contacts WHERE phone=? AND consent=1 AND unsubscribed=0',(phone,)).fetchone()
            if not contact: raise ValueError('Import this test number as an opted-in contact first.')
            if p.get('template'):
                t=next((t for t in templates() if t['name']==p.get('template') and t['language']==p.get('language') and t['status']=='APPROVED' and t['supported']),None)
                if not t: raise ValueError('Choose a supported approved template first.')
            else:
                body=str(p.get('body','')).strip()[:4096]
                if not body: raise ValueError('Write the message first.')
                if not window_state(phone)['open']: raise ValueError('This number has not written to you in the last 24 hours, so free text cannot be sent. Reply from your phone to this business number first.')
                t={'name':'free text','language':'','body':body}
            components=None
            base=public_base(); tracker=LinkTracker(base,text=bool(p.get('track'))) if base else None
            if p.get('template') and t.get('components') is not None: components=send_components(t['components'],p.get('params') or {},contact['name'],track=tracker)
            body_text=t['body'].replace('{{1}}',contact['name'] or 'there')
            if not p.get('template') and p.get('track') and tracker: body_text=tpl.track_text(body_text,tracker.config)
            with LOCK,connect() as c:
                campaign=c.execute("INSERT INTO campaigns(name,kind,body,template,language,tag,repeat,status,created,track) VALUES(?,'Test',?,?,?,?, 'once','completed',?,?)",('Test: '+t['name'],t['body'],t['name'],t['language'],'Test recipient',now(),1 if p.get('track') else 0)).lastrowid
                delivery=c.execute("INSERT INTO deliveries(campaign,run,contact,phone,status,created) VALUES(?,?,?,?, 'sending',?)",(campaign,now(),contact['id'],phone,now())).lastrowid
                if tracker and tracker.items: tracker.save(c,delivery,campaign,contact['id'],phone)
            template={'name':t['name'],'language':{'code':t['language']}}
            if components is not None:
                if components: template['components']=components
            elif '{{1}}' in t['body']: template['components']=[{'type':'body','parameters':[{'type':'text','text':contact['name'] or 'Client'}]}]
            try:
                if p.get('template'): payload={'messaging_product':'whatsapp','to':phone.lstrip('+'),'type':'template','template':template}
                else: payload={'messaging_product':'whatsapp','to':phone.lstrip('+'),'type':'text','text':{'body':body_text[:4096],'preview_url':False}}
                result=graph(s['phone_id']+'/messages',payload)
                status='accepted';mid=result['messages'][0]['id'];error=''
            except ValueError as e: status='failed';mid='';error=str(e)
            except Exception: status='uncertain';mid='';error='Connection interrupted. Check WhatsApp before resending.'
            with connect() as c:c.execute('UPDATE deliveries SET status=?,message_id=?,error=? WHERE id=?',(status,mid,error,delivery))
            return {'status':status,'error':error}
        elif self.path=='/api/conversations/read':
            with connect() as c:
                if p.get('all') is True:      # "Mark all as read": only Verdant's own unread badge; nothing is sent to WhatsApp or the customers
                    n=c.execute("UPDATE messages SET seen=1 WHERE direction='in' AND seen=0").rowcount
                    return {'ok':True,'marked':n}
                c.execute("UPDATE messages SET seen=1 WHERE phone=? AND direction='in'",(str(p.get('phone','')),))
        elif self.path=='/api/conversations/reply': return send_reply(str(p.get('phone','')),p.get('text'))
        elif self.path=='/api/test':
            # A local rendering test; deliberately does not send a WhatsApp message.
            return {'preview':str(p.get('body','')).replace('{{1}}',str(p.get('name','Arta'))),'sent':False}
        else: raise ValueError('Unknown action')
    def webhook(self,raw):
        s=get_settings(); secrets_=webhook_values('app_secret'); given_sig=self.headers.get('X-Hub-Signature-256','')
        if not secrets_:
            log('webhook POST rejected: no Meta App Secret saved in Settings')
            return self.respond({'error':'Invalid signature'},403)
        if not any(hmac.compare_digest('sha256='+hmac.new(x.encode(),raw,hashlib.sha256).hexdigest(),given_sig) for x in secrets_):
            log('webhook POST rejected: signature does not match the saved Meta App Secret')
            return self.respond({'error':'Invalid signature'},403)
        payload=json.loads(raw)
        for entry in payload.get('entry',[]):
            for change in entry.get('changes',[]):
                v=change.get('value',{})
                path,label=sender_for_phone_id(v.get('metadata',{}).get('phone_number_id'))
                log(f"webhook received: {change.get('field','unknown field')}"+(f' ({label})' if label else f" (main number or unknown id {v.get('metadata',{}).get('phone_number_id')})"))
                with use_db(path), LOCK, connect() as c:
                    for st in v.get('statuses',[]):
                        status=st.get('status')
                        if status not in ('sent','delivered','read','failed'): continue
                        old=c.execute('SELECT status FROM deliveries WHERE message_id=?',(st['id'],)).fetchone()
                        rank={'accepted':0,'sent':1,'delivered':2,'read':3,'failed':4}
                        if old and status in ('delivered','read'):
                            # When it happened, as Meta reports it (the status itself only ever moves forward).
                            try: when=datetime.fromtimestamp(int(st.get('timestamp')),timezone.utc).isoformat()
                            except (TypeError,ValueError): when=now()
                            c.execute('UPDATE deliveries SET delivered_at=COALESCE(delivered_at,?) WHERE message_id=?',(when,st['id']))
                            if status=='read': c.execute('UPDATE deliveries SET read_at=COALESCE(read_at,?) WHERE message_id=?',(when,st['id']))
                        if old and rank.get(status,0)>=rank.get(old['status'],0):
                            c.execute('UPDATE deliveries SET status=?,error=? WHERE message_id=?',(status,json.dumps(st.get('errors',[])) if st.get('errors') else '',st['id']))
                            log(f"delivery update for {mask(st.get('recipient_id'))}: {old['status']} -> {status}")
                        elif not old:
                            out=c.execute('SELECT status FROM messages WHERE wa_id=?',(st['id'],)).fetchone()
                            if out:
                                rank2={'accepted':0,'sent':1,'delivered':2,'read':3,'failed':4}
                                if rank2.get(status,0)>=rank2.get(out['status'],0): c.execute('UPDATE messages SET status=?,error=? WHERE wa_id=?',(status,json.dumps(st.get('errors',[])) if st.get('errors') else '',st['id']))
                                log(f"reply status for {mask(st.get('recipient_id'))}: {status}")
                            else: log(f'delivery update for a message Verdant did not send or cannot find: {status}')
                    names={ct.get('wa_id'):ct.get('profile',{}).get('name','') for ct in v.get('contacts',[])}
                    for m in v.get('messages',[]):
                        if 'type' not in m: m['type']='text' if 'text' in m else 'message'
                        text=message_text(m) if m.get('type') in ('text','button','interactive') else ''
                        stop=is_opt_out(text)
                        phone=chat_phone(m.get('from',''))
                        try: ts=datetime.fromtimestamp(int(m.get('timestamp')),timezone.utc).isoformat()
                        except (TypeError,ValueError): ts=now()
                        before=c.total_changes
                        c.execute("INSERT OR IGNORE INTO messages(wa_id,phone,name,direction,kind,body,status,created,seen) VALUES(?,?,?,'in',?,?,'received',?,0)",(m.get('id'),phone,names.get(m.get('from'),''),m.get('type','message'),message_text(m)[:4096],ts))
                        fresh=c.total_changes>before
                        known=c.execute('SELECT id FROM contacts WHERE phone=?',(phone,)).fetchone()
                        if not known: auto_list_add(c,c.execute("INSERT INTO contacts(name,phone,tag,consent,unsubscribed,created,source,status_changed) VALUES(?,?,'Inbound',0,?,?,'inbound',?)",(names.get(m.get('from'),''),phone,1 if stop else 0,now(),now())).lastrowid)
                        elif stop: c.execute('UPDATE contacts SET unsubscribed=1,status_changed=? WHERE phone=?',(now(),phone))
                        log(f"incoming {m.get('type','message')} from {mask(m.get('from'))}" + (' - OPT-OUT request, contact marked opted out' if stop else '') + (' - saved to Conversations' if fresh else ' - duplicate, ignored') + ('' if known else ' - new contact, status pending'))
        return self.respond({'ok':True})

if __name__=='__main__':
    init_all()
    threading.Thread(target=worker,daemon=True).start()
    print(f'Verdant is running at http://127.0.0.1:{PORT}',flush=True)
    log('Activity from the sender and from Meta webhooks will be listed here.')
    ThreadingHTTPServer(('127.0.0.1',PORT),Handler).serve_forever()
