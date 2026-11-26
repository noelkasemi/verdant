"""WhatsApp message templates, as plain functions with no network or database access.

describe()      what a template found on Meta needs before it can be sent
build_create()  the request that submits a new template to Meta for review
build_send()    the "components" part of a template message, from the saved campaign values
"""
import re

NAME_TOKEN = '{{name}}'          # in a campaign value: "use each customer's name"
VAR = re.compile(r'\{\{\s*(\w+)\s*\}\}')
HEADER_FORMATS = ('TEXT', 'IMAGE', 'VIDEO', 'DOCUMENT', 'LOCATION')
BUTTON_TYPES = ('QUICK_REPLY', 'URL', 'PHONE_NUMBER', 'COPY_CODE', 'CATALOG', 'MPM')
CATALOG_BUTTON_TEXT = {'catalog': 'View catalog', 'mpm': 'View items'}
LANGUAGE = re.compile(r'^[a-z]{2,3}(_[A-Z]{2})?$')


def variables(text):
    return VAR.findall(text or '')


def var_count(text):
    """Number of {{1}}, {{2}}… variables, or -1 when they are not numbered 1..n with no gaps."""
    found = variables(text)
    if not found: return 0
    if not all(v.isdigit() for v in found): return -1
    nums = sorted({int(v) for v in found})
    return len(nums) if nums == list(range(1, len(nums) + 1)) else -1


def _part(components, kind):
    return next((c for c in components or [] if str(c.get('type', '')).upper() == kind), None)


def describe(components, parameter_format=None):
    """Summarise a template's structure. 'supported' is False for anything Verdant cannot send yet."""
    comps = components or []
    why = []
    if str(parameter_format or 'POSITIONAL').upper() == 'NAMED': why.append('uses named variables')
    for c in comps:
        if str(c.get('type', '')).upper() not in ('HEADER', 'BODY', 'FOOTER', 'BUTTONS'):
            why.append('has a ' + str(c.get('type', '?')).lower().replace('_', ' ') + ' section')
    h, b, f, bt = (_part(comps, k) for k in ('HEADER', 'BODY', 'FOOTER', 'BUTTONS'))
    needs = {'header': None, 'header_text_var': False, 'body_vars': 0, 'url_buttons': [], 'copy_code': False, 'catalog': None}
    header = None
    if h:
        fmt = str(h.get('format', '')).upper()
        if fmt not in HEADER_FORMATS: why.append('has a ' + (fmt.lower() or 'unknown') + ' header')
        else:
            header = {'format': fmt, 'text': h.get('text', '')}
            if fmt == 'TEXT':
                n = var_count(h.get('text', ''))
                if n not in (0, 1): why.append('has an unusual header variable')
                needs['header_text_var'] = n == 1
            else: needs['header'] = fmt
    body = (b or {}).get('text', '')
    n = var_count(body)
    if n < 0: why.append('has variables that are not numbered {{1}}, {{2}}…')
    else: needs['body_vars'] = n
    buttons = []
    for i, x in enumerate((bt or {}).get('buttons', [])):
        t = str(x.get('type', '')).upper()
        if t not in BUTTON_TYPES:
            why.append('has a ' + (t.lower().replace('_', ' ') or 'unknown') + ' button'); continue
        item = {'index': i, 'type': t, 'text': x.get('text', ''), 'url': x.get('url', ''), 'phone': x.get('phone_number', ''), 'has_var': '{{' in x.get('url', '')}
        buttons.append(item)
        if t == 'URL' and item['has_var']: needs['url_buttons'].append({'index': i, 'text': item['text'], 'url': item['url']})
        if t == 'COPY_CODE': needs['copy_code'] = True
        if t == 'CATALOG': needs['catalog'] = 'CATALOG'
        if t == 'MPM': needs['catalog'] = 'MPM'
    return {'supported': not why, 'why': '; '.join(dict.fromkeys(why)), 'needs': needs, 'header': header, 'body': body,
            'footer': (f or {}).get('text', ''), 'buttons': buttons}


# ---------------------------------------------------------------- submitting a new template

def _text(spec, key, limit, label, required=False):
    value = str(spec.get(key) or '').strip()
    if required and not value: raise ValueError(f'{label} is required.')
    if len(value) > limit: raise ValueError(f'{label} can be at most {limit} characters (now {len(value)}).')
    return value


def _examples(text, given, label):
    n = var_count(text)
    if n < 0: raise ValueError(f'{label}: number the variables {{{{1}}}}, {{{{2}}}}… in order, without gaps.')
    given = [str(x or '').strip() for x in (given or [])]
    if n and (len(given) < n or not all(given[:n])): raise ValueError(f'{label}: give an example for each variable. Meta uses it to review the template.')
    if any(re.search(r'[\n\t]', x) for x in given[:n]): raise ValueError(f'{label}: examples must be one line.')
    return given[:n]


def build_create(spec, handle=None):
    """The request body for POST /<waba>/message_templates. Raises ValueError with a plain explanation."""
    name = str(spec.get('name') or '').strip()
    if not re.fullmatch(r'[a-z0-9_]{1,512}', name):
        raise ValueError('Name the template with lowercase letters, numbers and underscores only, e.g. beta_intro_sq.')
    language = str(spec.get('language') or '').strip()
    if not LANGUAGE.fullmatch(language): raise ValueError('Choose a language.')
    category = str(spec.get('category') or '').upper()
    if category not in ('MARKETING', 'UTILITY'): raise ValueError('Choose Marketing or Utility.')
    kind = str(spec.get('type') or 'default')
    if kind not in ('default', 'catalog', 'mpm'): raise ValueError('Choose a template type.')
    if kind != 'default' and category != 'MARKETING': raise ValueError('Catalog and product-list templates must be Marketing.')

    comps = []
    header = spec.get('header') or {}
    fmt = str(header.get('format') or 'NONE').upper()
    if kind == 'catalog' and fmt != 'NONE': raise ValueError('A catalog template cannot have a header. WhatsApp shows your catalog there instead.')
    if kind == 'mpm' and fmt != 'TEXT': raise ValueError('A product-list template needs a short text header, for example “Produktet tona”.')
    if fmt == 'TEXT':
        text = _text(header, 'text', 60, 'Header text', True)
        n = var_count(text)
        if n not in (0, 1): raise ValueError('The header can have one variable, {{1}}, at most.')
        part = {'type': 'HEADER', 'format': 'TEXT', 'text': text}
        if n: part['example'] = {'header_text': _examples(text, [header.get('example')], 'Header')}
        comps.append(part)
    elif fmt in ('IMAGE', 'VIDEO', 'DOCUMENT'):
        if not handle: raise ValueError('Add a sample ' + fmt.lower() + ' for the header. Meta reviews it with the template.')
        comps.append({'type': 'HEADER', 'format': fmt, 'example': {'header_handle': [handle]}})
    elif fmt == 'LOCATION': comps.append({'type': 'HEADER', 'format': 'LOCATION'})
    elif fmt != 'NONE': raise ValueError('Choose a header type.')

    body = _text(spec, 'body', 1024, 'The message', True)
    if re.match(r'^\s*\{\{', body) or re.search(r'\}\}\s*[.!?…]*\s*$', body):
        raise ValueError('The message cannot start or end with a variable. Add a few words before or after it.')
    part = {'type': 'BODY', 'text': body}
    ex = _examples(body, spec.get('examples'), 'The message')
    if ex: part['example'] = {'body_text': [ex]}
    comps.append(part)

    footer = _text(spec, 'footer', 60, 'Footer')
    if variables(footer): raise ValueError('The footer cannot contain variables.')
    if footer: comps.append({'type': 'FOOTER', 'text': footer})

    buttons = []
    if kind in CATALOG_BUTTON_TEXT:
        buttons.append({'type': kind.upper(), 'text': CATALOG_BUTTON_TEXT[kind]})
    else:
        raw = spec.get('buttons') or []
        if len(raw) > 10: raise ValueError('A template can have at most 10 buttons.')
        for x in raw:
            t = str(x.get('type') or '').upper()
            if t == 'QUICK_REPLY':
                buttons.append({'type': t, 'text': _text(x, 'text', 25, 'Button text', True)})
            elif t == 'URL':
                text = _text(x, 'text', 25, 'Website button text', True)
                url = _text(x, 'url', 2000, 'Website address', True)
                if not url.lower().startswith('https://'): raise ValueError('Website buttons need an address starting with https://')
                n = len(variables(url))
                b = {'type': t, 'text': text, 'url': url}
                if n:
                    if n != 1 or not re.search(r'\{\{1\}\}$', url): raise ValueError('A website address can have one variable, {{1}}, at the very end.')
                    sample = str(x.get('example') or '').strip()
                    if not sample: raise ValueError('Give an example for the website variable, e.g. summer2026.')
                    b['example'] = [url.replace('{{1}}', sample)]
                buttons.append(b)
            elif t == 'PHONE_NUMBER':
                text = _text(x, 'text', 25, 'Call button text', True)
                phone = re.sub(r'[\s()\-+]', '', str(x.get('phone') or ''))
                if not re.fullmatch(r'\d{7,15}', phone): raise ValueError('Call buttons need a full phone number with country code, e.g. +355 69 123 4567.')
                buttons.append({'type': t, 'text': text, 'phone_number': '+' + phone})
            elif t == 'COPY_CODE':
                code = _text(x, 'example', 15, 'Offer code', True)
                buttons.append({'type': t, 'example': code})
            else: raise ValueError('Unknown button type.')
        counts = {k: sum(1 for b in buttons if b['type'] == k) for k in ('URL', 'PHONE_NUMBER', 'COPY_CODE')}
        if counts['URL'] > 2: raise ValueError('A template can have at most 2 website buttons.')
        if counts['PHONE_NUMBER'] > 1: raise ValueError('A template can have only 1 call button.')
        if counts['COPY_CODE'] > 1: raise ValueError('A template can have only 1 copy-code button.')
        flags = [b['type'] == 'QUICK_REPLY' for b in buttons]
        changes = sum(1 for i in range(1, len(flags)) if flags[i] != flags[i - 1])
        if changes > 1 or (changes == 1 and flags[0] and flags[-1]): raise ValueError('Put all quick-reply buttons together, either before or after the other buttons.')
    if buttons: comps.append({'type': 'BUTTONS', 'buttons': buttons})
    return {'name': name, 'language': language, 'category': category, 'components': comps}


# ---------------------------------------------------------------- sending a template

def clean_param(value, limit=1024):
    """WhatsApp rejects line breaks, tabs and runs of spaces inside a variable."""
    return re.sub(r'\s+', ' ', str(value or '')).strip()[:limit]


def _ids(text):
    items = [x.strip() for x in re.split(r'[,\n;]+', str(text or '')) if x.strip()]
    return list(dict.fromkeys(items))


URL_IN_TEXT = re.compile(r'https?://[^\s<>"\']+', re.I)
TRAILING = '.,;:!?)]}'


def track_text(text, track):
    """Swap every web address in a text for its counted short link. Punctuation after an address stays where it was."""
    def one(m):
        url = m.group(0); tail = ''
        while url and url[-1] in TRAILING: tail = url[-1] + tail; url = url[:-1]
        if not url or url.startswith(track['prefix']): return m.group(0)
        return track['prefix'] + track['make'](url, '') + tail
    return URL_IN_TEXT.sub(one, text)


def tracked_button(button, track):
    """True when this button's link is built on Verdant's own counted-link address, so each message can carry its own code."""
    return bool(track) and button['type'] == 'URL' and button['has_var'] and button['url'].split('{{')[0] == track['prefix']


def build_send(components, params, name, media_ref=None, track=None):
    """Components for one message. `media_ref(format, header_values)` returns {'id':…} or {'link':…}.
    `track` = {'prefix': counted-link address, 'make': function(url, label) -> code} turns on click counting."""
    params = params or {}
    info = describe(components)
    if not info['supported']: raise ValueError('This template ' + info['why'] + ', which Verdant cannot send yet.')
    need = info['needs']
    person = clean_param(name) or 'Client'
    out = []
    h = params.get('header') or {}
    fmt = (info['header'] or {}).get('format')
    if fmt == 'TEXT' and need['header_text_var']:
        raw = str(h.get('text') or '').strip() or NAME_TOKEN
        out.append({'type': 'header', 'parameters': [{'type': 'text', 'text': clean_param(raw.replace(NAME_TOKEN, person), 60)}]})
    elif fmt in ('IMAGE', 'VIDEO', 'DOCUMENT'):
        if media_ref is None: raise ValueError('This template needs a ' + fmt.lower() + '.')
        ref = dict(media_ref(fmt, h))
        if fmt == 'DOCUMENT' and h.get('filename'): ref['filename'] = clean_param(h['filename'], 240)
        out.append({'type': 'header', 'parameters': [{'type': fmt.lower(), fmt.lower(): ref}]})
    elif fmt == 'LOCATION':
        try: lat, lng = float(h.get('latitude')), float(h.get('longitude'))
        except (TypeError, ValueError): raise ValueError('Enter the latitude and longitude for the location.')
        if not (-90 <= lat <= 90 and -180 <= lng <= 180): raise ValueError('That latitude or longitude is not valid.')
        loc = {'latitude': str(lat), 'longitude': str(lng)}
        for k in ('name', 'address'):
            if clean_param(h.get(k)): loc[k] = clean_param(h.get(k), 200)
        out.append({'type': 'header', 'parameters': [{'type': 'location', 'location': loc}]})
    if need['body_vars']:
        values = list(params.get('body') or [])
        ps = []
        for i in range(need['body_vars']):
            raw = str(values[i] if i < len(values) and values[i] is not None else '')
            if i == 0 and not raw.strip(): raw = NAME_TOKEN        # {{1}} has always meant the customer's name
            text = clean_param(raw.replace(NAME_TOKEN, person))
            if track and text and track.get('text'): text = clean_param(track_text(text, track))
            if not text: raise ValueError('Fill in a value for {{' + str(i + 1) + '}}.')
            ps.append({'type': 'text', 'text': text})
        out.append({'type': 'body', 'parameters': ps})
    cat = params.get('catalog') or {}
    for b in info['buttons']:
        i = b['index']
        if tracked_button(b, track):
            dest = clean_param((params.get('urls') or {}).get(str(i)), 1500)
            if not re.match(r'^https?://\S+$', dest, re.I): raise ValueError('Enter the full web address the “' + b['text'] + '” button should open, starting with https://')
            out.append({'type': 'button', 'sub_type': 'url', 'index': str(i), 'parameters': [{'type': 'text', 'text': track['make'](dest, b['text'])}]})
        elif b['type'] == 'URL' and b['has_var']:
            suffix = clean_param((params.get('urls') or {}).get(str(i)))
            if not suffix: raise ValueError('Fill in the ending of the “' + b['text'] + '” link.')
            out.append({'type': 'button', 'sub_type': 'url', 'index': str(i), 'parameters': [{'type': 'text', 'text': suffix}]})
        elif b['type'] == 'COPY_CODE':
            code = clean_param(params.get('code'), 15)
            if not code: raise ValueError('Fill in the offer code to copy.')
            out.append({'type': 'button', 'sub_type': 'copy_code', 'index': str(i), 'parameters': [{'type': 'coupon_code', 'coupon_code': code}]})
        elif b['type'] == 'CATALOG':
            thumb = clean_param(cat.get('thumb'), 100)
            if thumb: out.append({'type': 'button', 'sub_type': 'CATALOG', 'index': i, 'parameters': [{'type': 'action', 'action': {'thumbnail_product_retailer_id': thumb}}]})
        elif b['type'] == 'MPM':
            thumb = clean_param(cat.get('thumb'), 100)
            items = _ids(cat.get('items'))
            if not thumb: raise ValueError('Enter the product ID (SKU) whose picture is shown on the message.')
            if not items: raise ValueError('List at least one product ID (SKU) to show.')
            if len(items) > 30: raise ValueError('A product list can show at most 30 products.')
            title = clean_param(cat.get('section') or 'Products', 24)
            out.append({'type': 'button', 'sub_type': 'mpm', 'index': i, 'parameters': [{'type': 'action', 'action': {
                'thumbnail_product_retailer_id': thumb, 'sections': [{'title': title, 'product_items': [{'product_retailer_id': x} for x in items]}]}}]})
    return out
