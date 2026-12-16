"""Reports as files: Excel (.xlsx) and PDF, each either "visual" (charts and styling) or "data" (plain tables).

make(fmt, kind, report, rows, campaign, business, tz) -> bytes
`report` is reports.build(), `rows` the per-message list from reports.all_rows_for_export(), `campaign` an optional reports.campaign_report().
"""
import io
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.formatting.rule import ColorScaleRule, DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import minipdf
import reports

# Colours (light paper). The same roles as the Reports page: delivered and read are steps of the brand green.
INK, MUTED, LINE, GREEN, LIME, PAPER = '#172e28', '#76847d', '#e3e9e3', '#176b4a', '#d8f29a', '#f6f8f4'
C_SENT, C_DELIVERED, C_READ, C_REPLIED, C_CLICKS, C_FAILED = '#8fbfa5', '#3f9f75', '#0e7049', '#2a78d6', '#eb6834', '#d03b3b'
DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
STATUS = {'read': 'Read', 'delivered': 'Delivered', 'sent': 'Sent', 'accepted': 'Sent', 'failed': 'Failed', 'queued': 'Waiting to send', 'sending': 'Sending',
          'skipped': 'Skipped', 'uncertain': 'Unclear', 'cancelled': 'Cancelled'}
PERIOD_NAME = {'today': 'Today', '7': 'Last 7 days', '14': 'Last 14 days', '30': 'Last 30 days', '60': 'Last 60 days', '90': 'Last 90 days',
               '180': 'Last 180 days', '365': 'Last 12 months', 'all': 'All time', 'custom': 'Custom period'}
MAX_PDF_ROWS = 3000
KPI_BASE = {'Delivered': 'sent', 'Read': 'delivered', 'Replied': 'delivered', 'Link clicks': 'delivered', 'Link visits': 'delivered', 'Failed': 'sent'}


# ---------- shared formatting ----------

def pct(x, digits=None):
    if x is None: return '–'
    v = x * 100
    return f'{v:.{1 if digits is None and 0 < v < 10 and v != round(v) else 0}f}%' if digits is None else f'{v:.{digits}f}%'


def num(n): return f'{int(n or 0):,}'
MONEY = '"$"#,##0.00'


def money(n): return '–' if n is None else f'${float(n):,.2f}'


def _change(cur, prev):
    if prev is None or not prev: return ''
    return f'{(cur - prev) / prev:+.0%}'


SPEND_NOTE = 'Money is what Meta billed for messages (marketing, utility and authentication templates). Service replies within the free monthly allowance cost nothing. Meta reports a day late and bills per message, not per campaign, so a campaign’s cost is an estimate: its delivered messages x the average price of a paid message.'


def numd(n): return '–' if n is None else f'{int(n):,}'      # a dash where a number is not available (e.g. clicks that are not counted)


def click_source(rep):
    """'ga4' (visits counted by Google Analytics), 'meta' (Meta counts taps on template buttons), 'own' (short links counted by Verdant earlier) or 'none' (clicks are not counted)."""
    return rep.get('clicks_source') or 'own'


def CLK(src):
    return 'Link visits' if src == 'ga4' else 'Link clicks'


CLICK_NOTE = {
    'ga4': 'Link visits are visits to your website counted by Google Analytics: people who arrived directly or from WhatsApp. A tap that is not followed by a page load, visitors who decline cookies and your own test visits are not counted exactly. Where several campaigns linked to the same page within two weeks, a campaign’s visits are an estimate (marked ~).',
    'meta': 'Link clicks are taps on template buttons, counted by Meta per template and day. Where several campaigns used the same template in the same week, a campaign’s clicks are an estimate (marked ~).',
    'own': 'Link clicks count only the short links Verdant creates; clicks by link-preview programs are left out.',
    'none': 'Link clicks are not being counted yet. Connect Google Analytics in Reports, Links.',
}


def nice_date(iso):
    d = date.fromisoformat(iso[:10]); return f'{d.day} {d.strftime("%b %Y")}'


def period_text(rep):
    p = rep['period']
    span = nice_date(p['from']) if p['from'] == p['to'] else f"{nice_date(p['from'])} – {nice_date(p['to'])}"
    return f"{PERIOD_NAME.get(p['key'], 'Period')} · {span}"


def local(iso, tz):
    if not iso: return ''
    try: d = datetime.fromisoformat(iso)
    except ValueError: return str(iso)
    if d.tzinfo is None: return str(iso)
    return d.astimezone(tz).strftime('%Y-%m-%d %H:%M')


def change_text(cur, prev, rate=False):
    """'+12%' for counts, '+3 pts' for rates; empty when there is nothing to compare."""
    if prev is None or cur is None: return ''
    if rate:
        d = round((cur - prev) * 100)
        return f'{d:+d} pts' if d else 'no change'
    if not prev: return 'new' if cur else ''
    d = round((cur - prev) / prev * 100)
    return f'{d:+d}%' if d else 'no change'


def filter_text(rep, camp_name=None):
    f, bits = rep['filters'], []
    if f.get('campaign') and camp_name: bits.append('Campaign: ' + camp_name)
    if f.get('list'): bits.append('One list only')
    if f.get('tests'): bits.append('Test messages included')
    return ' · '.join(bits)


def kpi_list(rep):
    c, p = rep['kpis']['cur'], rep['kpis']['prev'] or {}
    g = lambda k: p.get(k) if p else None
    return [
        ('Messages sent', c['attempted'], None, change_text(c['attempted'], g('attempted')), 'Messages Verdant handed to WhatsApp'),
        ('Delivered', c['delivered'], c['delivery_rate'], change_text(c['delivery_rate'], g('delivery_rate'), True), 'Reached the phone, as % of sent'),
        ('Read', c['read'], c['read_rate'], change_text(c['read_rate'], g('read_rate'), True), 'Opened, as % of delivered (needs read receipts on)'),
        ('Replied', c['replied'], c['reply_rate'], change_text(c['reply_rate'], g('reply_rate'), True), 'Wrote back within 7 days, as % of delivered'),
        _click_kpi(rep, c, g),
        ('Failed', c['failed'], c['fail_rate'], change_text(c['fail_rate'], g('fail_rate'), True), 'Different numbers that could not be reached (a number failing again in a retry counts once), as % of numbers tried'),
    ]


def _click_kpi(rep, c, g):
    src = click_source(rep)
    if src == 'none': return ('Link clicks', None, None, '', 'Not counted yet (connect Google Analytics in Reports, Links)')
    how = {'meta': 'counted by Meta from template buttons', 'ga4': 'visits counted by Google Analytics'}.get(src, 'counted links only')
    return (CLK(src), c['clicks'], c['click_rate'], change_text(c['click_rate'], g('click_rate'), True), f"{c['clickers']} people, as % of delivered ({how})")


def message_rows(rows, tz, with_clicks=True):
    out = [[r['name'], r['phone'], r['campaign'], STATUS.get(r['status'], r['status']), r['reason'] if r['status'] == 'failed' else '',
            local(r['sent_at'], tz), local(r['delivered_at'], tz), local(r['read_at'], tz), 'Yes' if r['replied'] else ''] for r in rows]
    if with_clicks:
        for o, r in zip(out, rows): o.append(r['clicks'] or 0)
    return out


MESSAGE_HEAD = ['Name', 'Phone number', 'Campaign', 'Status', 'Reason it failed', 'Sent', 'Delivered', 'Read', 'Replied']
CLICK_HEAD = 'Link clicks'      # only when Verdant counted the links itself; Meta does not say who tapped


# ---------- Excel ----------

def _fill(hex_): return PatternFill('solid', fgColor=hex_.lstrip('#').upper())


def _font(**kw): return Font(name='Calibri', **kw)


def _put(ws, row, col, value, number_format=None, bold=False, color=None, fill=None, align=None, wrap=False, size=None):
    cell = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str):
        cell.data_type = 's'
    if number_format: cell.number_format = number_format
    if bold or color or size: cell.font = _font(bold=bold, color=(color or INK).lstrip('#').upper(), size=size or 11)
    if fill: cell.fill = _fill(fill)
    if align or wrap: cell.alignment = Alignment(horizontal=align, vertical='center' if not wrap else 'top', wrap_text=wrap)
    return cell


def _table(ws, top, left, head, body, formats=None, widths=None, plain=False, zebra=True):
    """Header row plus body rows; returns the row after the last. formats: {column index: number format}."""
    thin = Side(style='thin', color='E3E9E3')
    for j, h in enumerate(head):
        c = _put(ws, top, left + j, h, bold=True, color='#ffffff' if not plain else INK, fill=GREEN if not plain else '#e8efe9', align='left' if j == 0 or not formats or j not in formats else 'right')
        c.border = Border(bottom=thin)
    for i, row in enumerate(body, 1):
        for j, v in enumerate(row):
            c = _put(ws, top + i, left + j, v, number_format=(formats or {}).get(j), align='right' if (formats or {}).get(j) else None)
            if zebra and not plain and i % 2 == 0: c.fill = _fill('#f6f8f4')
    for j, h in enumerate(head):
        w = (widths or {}).get(j)
        if w is None:
            longest = max([len(str(h))] + [len(str(r[j])) for r in body[:200] if j < len(r) and r[j] is not None])
            w = min(48, max(10, longest + 2))
        letter = get_column_letter(left + j)
        ws.column_dimensions[letter].width = max(ws.column_dimensions[letter].width or 0, w)
    return top + len(body) + 1


def _sheet_title(ws, title, sub):
    ws.sheet_view.showGridLines = False
    _put(ws, 1, 1, title, bold=True, size=18, color=GREEN)
    _put(ws, 2, 1, sub, color=MUTED)
    ws.row_dimensions[1].height = 28


def _color_scale(ws, ref, lo='#ffffff', hi=GREEN):
    ws.conditional_formatting.add(ref, ColorScaleRule(start_type='min', start_color=lo.lstrip('#').upper(), end_type='max', end_color=hi.lstrip('#').upper()))


def _bars(ws, ref, color=GREEN):
    ws.conditional_formatting.add(ref, DataBarRule(start_type='num', start_value=0, end_type='num', end_value=1, color=color.lstrip('#').upper(), showValue=True))


def _series_style(series, color, line=False, width=22000):
    c = color.lstrip('#').upper()
    if line:
        series.graphicalProperties = GraphicalProperties(); series.graphicalProperties.line.solidFill = c; series.graphicalProperties.line.width = width; series.smooth = False
        series.marker.symbol = 'none'
    else:
        series.graphicalProperties = GraphicalProperties(solidFill=c); series.graphicalProperties.line.solidFill = c


def _spend_rows(g):
    cur = g['cur']; prev = g.get('prev')
    rows = [['Total spent', cur['total'], cur.get('paid_volume'), _change(cur['total'], prev['total'] if prev else None),
             'Everything Meta billed for messages in this period.' if not cur.get('estimated') else 'Estimated cost of the chosen campaign.']]
    for x in cur['by_category']:
        rows.append([x['label'], x['cost'], x['volume'], '', 'Free: messages sent inside the 24-hour customer window, up to the monthly allowance.' if x['category'] == 'SERVICE' else ''])
    if cur.get('avg_paid') is not None: rows.append(['Average price of a paid message', cur['avg_paid'], None, '', 'Cost divided by the number of paid messages.'])
    return rows


def _spend_block(ws, row, rep, visual):
    g = rep.get('spend') or {}
    if not g.get('on'): return row
    _put(ws, row, 1, 'Spent on messages', bold=True, size=13, color=GREEN); row += 1
    row = _table(ws, row, 1, ['Measure', 'Amount', 'Messages', 'Change vs previous period', 'What it means'], _spend_rows(g), formats={1: MONEY, 2: '#,##0'}, plain=not visual) + 1
    return row


def _spend_sheet(wb, rep, sub, visual):
    g = rep.get('spend') or {}
    if not g.get('on'): return
    ws = wb.create_sheet('Spend')
    _sheet_title(ws, 'Spent on messages', sub)
    row = _table(ws, 4, 1, ['Measure', 'Amount', 'Messages', 'Change vs previous period', 'What it means'], _spend_rows(g), formats={1: MONEY, 2: '#,##0'}, widths={0: 34, 1: 14, 2: 12, 3: 26, 4: 70}, plain=not visual) + 1
    _put(ws, row, 1, SPEND_NOTE + (' ' + g['note'] if g.get('note') else ''), color=MUTED); row += 2
    days = g['cur'].get('days') or []
    if days:
        _put(ws, row, 1, 'By day', bold=True, size=13, color=GREEN)
        top = row + 1
        end = _table(ws, top, 1, ['Date', 'Spent', 'Marketing', 'Utility', 'Other', 'Paid messages', 'Free service messages'],
                     [[date.fromisoformat(d['date']), d['cost'], d['marketing'], d['utility'], d['other'], d['paid'], d['service']] for d in days],
                     formats={0: 'dd mmm yyyy', 1: MONEY, 2: MONEY, 3: MONEY, 4: MONEY, 5: '#,##0', 6: '#,##0'}, plain=not visual)
        if visual and len(days) > 1:
            from openpyxl.chart import BarChart, Reference
            ch = BarChart(); ch.type = 'col'; ch.title = 'Spent per day'; ch.legend = None; ch.height = 7.5; ch.width = 18
            ch.add_data(Reference(ws, min_col=2, min_row=top + 1, max_row=end - 1), titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=1, min_row=top + 2, max_row=end - 1))
            ws.add_chart(ch, f'I{top}')
        row = end + 2
    camps = [c for c in rep['campaigns'] if c.get('cost') is not None and (c.get('cost') or 0) > 0]
    if camps:
        _put(ws, row, 1, 'Estimated cost per campaign', bold=True, size=13, color=GREEN)
        _table(ws, row + 1, 1, ['Campaign', 'Messages delivered', 'Estimated cost'], [[c['name'], c['delivered'], c['cost']] for c in sorted(camps, key=lambda x: -x['cost'])], formats={1: '#,##0', 2: MONEY}, plain=not visual)


def _links_ga4_sheet(ws, g, visual):
    """Visits counted by Google Analytics: by page, by source and by day."""
    tot = g.get('totals') or {}
    row = _table(ws, 4, 1, ['Measure', 'Number'], [['Visits from WhatsApp links', tot.get('visits', 0)], ['People (counted per day)', tot.get('people', 0)],
                                                   ['Visits from other sources (not counted above)', tot.get('other', 0)]], formats={1: '#,##0'}, plain=not visual) + 1
    if g.get('note'): _put(ws, row, 1, g['note'], color=MUTED); row += 2
    _put(ws, row, 1, 'By page', bold=True, size=13, color=GREEN)
    row = _table(ws, row + 1, 1, ['Page', 'Visits', 'People', 'Campaigns linking to it'], [[x['page'], x['visits'], x['people'], ', '.join(x['campaigns'])] for x in g.get('pages', [])],
                 formats={1: '#,##0', 2: '#,##0'}, widths={0: 46, 3: 50}, plain=not visual) + 1
    _put(ws, row, 1, 'By source', bold=True, size=13, color=GREEN)
    row = _table(ws, row + 1, 1, ['Source', 'Medium', 'Visits', 'People', 'Counted as WhatsApp'], [[x['source'], x['medium'], x['visits'], x['people'], 'Yes' if x['counted'] else 'No'] for x in g.get('sources', [])],
                 formats={2: '#,##0', 3: '#,##0'}, plain=not visual) + 1
    _put(ws, row, 1, 'By day', bold=True, size=13, color=GREEN)
    _table(ws, row + 1, 1, ['Date', 'Visits', 'People'], [[date.fromisoformat(d['date']), d['visits'], d['people']] for d in g.get('days', [])], formats={0: 'dd mmm yyyy', 1: '#,##0', 2: '#,##0'}, plain=not visual)


def _links_meta_sheet(ws, m, visual):
    """Meta's click numbers: by button, by template and by day (Meta counts per template and day, never per person)."""
    tot = m.get('totals') or {}
    row = _table(ws, 4, 1, ['Measure', 'Number'], [['Link taps', tot.get('clicks', 0)], ['People who tapped', tot.get('people', 0)], ['Quick-reply taps', tot.get('taps', 0)]], formats={1: '#,##0'}, plain=not visual) + 1
    if m.get('note'): _put(ws, row, 1, m['note'], color=MUTED); row += 2
    _put(ws, row, 1, 'By button', bold=True, size=13, color=GREEN)
    row = _table(ws, row + 1, 1, ['Template', 'Button', 'What it does', 'Taps', 'People'],
                 [[b['template'], b['label'], 'Opens a link' if b['kind'] == 'link' else 'Quick reply', b['clicks'], b['people']] for b in m.get('buttons', [])], formats={3: '#,##0', 4: '#,##0'}, plain=not visual) + 1
    _put(ws, row, 1, 'By template', bold=True, size=13, color=GREEN)
    row = _table(ws, row + 1, 1, ['Template', 'Messages', 'Delivered', 'Read', 'Link taps', 'People who tapped', 'Click rate'],
                 [[t['name'], t['sent'], t['delivered'], t['read'], t['clicks'], t['people'], t['rate']] for t in m.get('templates', [])], formats={1: '#,##0', 2: '#,##0', 3: '#,##0', 4: '#,##0', 5: '#,##0', 6: '0.0%'}, plain=not visual) + 1
    _put(ws, row, 1, 'By day (UTC)', bold=True, size=13, color=GREEN)
    _table(ws, row + 1, 1, ['Date', 'Link taps', 'People who tapped', 'Quick-reply taps'],
           [[date.fromisoformat(d['date']), d['url'] or d['unique'], d['unique'] or d['url'], d['taps']] for d in m.get('days', [])], formats={0: 'dd mmm yyyy', 1: '#,##0', 2: '#,##0', 3: '#,##0'}, plain=not visual)
    ws.column_dimensions['A'].width = 30


def xlsx_bytes(kind, rep, rows, camp, business, tz, replies=None):
    visual = kind == 'visual'
    wb = Workbook(); ws = wb.active; ws.title = 'Overview' if visual else 'Summary'
    sub = period_text(rep) + (('  ·  ' + filter_text(rep, camp['campaign']['name'] if camp else None)) if filter_text(rep, camp['campaign']['name'] if camp else None) else '')
    _sheet_title(ws, f'{business} · messaging report', sub)
    ws.column_dimensions['A'].width = 26
    # key numbers
    kp = kpi_list(rep); top = 4
    head = ['Measure', 'This period', 'Rate', 'Change vs previous period', 'What it means']
    body = [[n, v, r, ch, hint] for n, v, r, ch, hint in kp]
    end = _table(ws, top, 1, head, body, formats={1: '#,##0', 2: '0.0%'}, widths={0: 26, 1: 14, 2: 10, 3: 26, 4: 54}, plain=not visual)
    row = _spend_block(ws, end + 1, rep, visual)
    if rep['insights']:
        _put(ws, row, 1, 'What stands out', bold=True, size=13, color=GREEN); row += 1
        for i in rep['insights']:
            _put(ws, row, 1, '•  ' + i['text']); row += 1
        row += 1
    a = rep['audience']
    _put(ws, row, 1, 'Your audience', bold=True, size=13, color=GREEN); row += 1
    row = _table(ws, row, 1, ['Measure', 'Number'], [['People on your list', a['total']], ['Opted in (can be messaged)', a['opted_in']], ['Opted out', a['opted_out']], ['Waiting for consent', a['pending']],
                                                      ['New contacts in this period', a['new']], ['Opted out in this period', a['left']], ['Messages received from customers', a['inbound']], ['Different people who wrote to you', a['talkers']]],
                 formats={1: '#,##0'}, plain=not visual) + 1
    note_row = row
    _put(ws, note_row, 1, 'Replies count when someone writes back within 7 days of a delivered message. Read receipts only exist for people who have them switched on. ' + CLICK_NOTE[click_source(rep)], color=MUTED)
    # over time
    daily = rep['daily']; au = {d['date']: d for d in rep['audience']['daily']}
    ws2 = wb.create_sheet('Over time')
    _sheet_title(ws2, 'Over time', sub + ('  ·  one row per week' if rep['period']['granularity'] == 'week' else '  ·  one row per day'))
    src = click_source(rep); has_clicks = src != 'none'
    drows = [[date.fromisoformat(d['date']), d['attempted'], d['delivered'] + d['read'], d['read'], d['failed'], d['replied']] + ([d['clicks']] if has_clicks else []) +
             [au.get(d['date'], {}).get('new', 0), au.get(d['date'], {}).get('inbound', 0)] for d in daily]
    dhead = ['Date' if rep['period']['granularity'] == 'day' else 'Week starting', 'Sent', 'Delivered', 'Read', 'Failed', 'Replied'] + ([CLK(src)] if has_clicks else []) + ['New contacts', 'Messages received']
    _table(ws2, 4, 1, dhead, drows, formats={0: 'dd mmm yyyy', **{i: '#,##0' for i in range(1, len(dhead))}}, plain=not visual)
    ws2.column_dimensions['A'].width = 18
    # campaigns
    ws3 = wb.create_sheet('Campaigns')
    _sheet_title(ws3, 'Campaigns', sub)
    crow = [[c['name'], c['template'] or 'Free text', c['audience'], local(c['first'], tz), c['attempted'], c['delivered'], c['delivery_rate'], c['read'], c['read_rate'], c['replied'], c['reply_rate']] +
            ([c['clicks'], c['clickers']] if has_clicks else []) + [c['failed'], c['fail_rate']] + (['~ estimate' if c.get('clicks_shared') else ''] if src in ('meta', 'ga4') else []) for c in rep['campaigns']]
    chead = ['Campaign', 'Template', 'Audience', 'First message', 'Sent', 'Delivered', 'Delivered %', 'Read', 'Read %', 'Replied', 'Replied %'] + ([CLK(src), 'People who visited' if src == 'ga4' else 'People who clicked'] if has_clicks else []) + ['Failed', 'Failed %'] + (['Clicks are' if src == 'meta' else 'Visits are'] if src in ('meta', 'ga4') else [])
    cfmt = {4: '#,##0', 5: '#,##0', 6: '0.0%', 7: '#,##0', 8: '0.0%', 9: '#,##0', 10: '0.0%'}
    j = 11
    if has_clicks: cfmt[j] = '#,##0'; cfmt[j + 1] = '#,##0'; j += 2
    cfmt[j] = '#,##0'; cfmt[j + 1] = '0.0%'
    if (rep.get('spend') or {}).get('on'):
        chead.append('Estimated cost'); cfmt[len(chead) - 1] = MONEY
        for r_, c_ in zip(crow, rep['campaigns']): r_.append(c_.get('cost'))
    _table(ws3, 4, 1, chead, crow, formats=cfmt, plain=not visual)
    if src == 'ga4' and crow: _put(ws3, 6 + len(crow), 1, 'Google Analytics counts visits to each page, so a campaign’s visits are worked out from the campaign that sent a link to that page most recently. “~ estimate” means another campaign linked to the same page within two weeks.', color=MUTED)
    if src == 'meta' and crow: _put(ws3, 6 + len(crow), 1, 'Meta counts taps per template and day, so a campaign’s clicks are worked out from the template it sent most recently. “~ estimate” means another campaign used the same template that week.', color=MUTED)
    ws3.freeze_panes = 'B5'
    if visual and crow:
        for col in ('G', 'I', 'K'): _bars(ws3, f'{col}5:{col}{4 + len(crow)}')
    _spend_sheet(wb, rep, sub, visual)
    # lists
    ws4 = wb.create_sheet('Lists')
    _sheet_title(ws4, 'Lists', sub + '  ·  a person on several lists is counted in each')
    lclick = src == 'own'
    _table(ws4, 4, 1, ['List', 'Sent', 'Delivered', 'Delivered %', 'Read', 'Read %', 'Replied', 'Replied %'] + (['Link clicks'] if lclick else []) + ['Failed'],
           [[l['name'], l['attempted'], l['delivered'], l['delivery_rate'], l['read'], l['read_rate'], l['replied'], l['reply_rate']] + ([l['clicks']] if lclick else []) + [l['failed']] for l in rep['lists']],
           formats={1: '#,##0', 2: '#,##0', 3: '0.0%', 4: '#,##0', 5: '0.0%', 6: '#,##0', 7: '0.0%', 8: '#,##0', 9: '#,##0'}, plain=not visual)
    # problems
    ws5 = wb.create_sheet('Delivery problems')
    _sheet_title(ws5, 'Delivery problems', sub)
    _table(ws5, 4, 1, ['What happened', 'Numbers', 'Campaigns affected', 'What to do', 'Meta error code'], [[f['title'], f['count'], f['campaigns'], f['advice'], f['code'] or ''] for f in rep['failures']],
           formats={1: '#,##0', 2: '#,##0'}, widths={0: 38, 3: 80}, plain=not visual)
    # links
    ws6 = wb.create_sheet('Links')
    _sheet_title(ws6, CLK(src), sub + {'ga4': '  ·  visits counted by Google Analytics', 'meta': '  ·  counted by Meta (taps on template buttons)', 'own': '  ·  counted links only', 'none': '  ·  not counted yet'}[src])
    if src == 'ga4':
        _links_ga4_sheet(ws6, rep['links'].get('ga4') or {}, visual)
    elif src == 'meta':
        _links_meta_sheet(ws6, rep['links'].get('meta') or {}, visual)
    elif src == 'none':
        _put(ws6, 4, 1, CLICK_NOTE['none'], color=MUTED)
    else:
        _table(ws6, 4, 1, ['Campaign', 'Button or link', 'Address', 'Messages with this link', 'People who clicked', 'Click rate', 'Total clicks'],
               [[t['campaign_name'], t['label'] or 'Link in text', t['url'], t['sent'], t['clickers'], t['rate'], t['clicks']] for t in rep['links']['tracked']],
               formats={3: '#,##0', 4: '#,##0', 5: '0.0%', 6: '#,##0'}, widths={2: 60}, plain=not visual)
    # people
    ws7 = wb.create_sheet('Engaged people')
    _sheet_title(ws7, 'Engaged people', sub + ('  ·  people who replied or clicked a counted link' if src == 'own' else '  ·  people who replied'))
    if src == 'own':
        _table(ws7, 4, 1, ['Name', 'Phone number', 'Replies', 'Link clicks', 'Campaigns', 'Last message'],
               [[p['name'], p['phone'], p['replied'], p['clicks'], p['campaigns'], local(p['last'], tz)] for p in rep['engaged']], formats={2: '#,##0', 3: '#,##0', 4: '#,##0'}, plain=not visual)
    else:
        _table(ws7, 4, 1, ['Name', 'Phone number', 'Replies', 'Campaigns', 'Last message'],
               [[p['name'], p['phone'], p['replied'], p['campaigns'], local(p['last'], tz)] for p in rep['engaged']], formats={2: '#,##0', 3: '#,##0'}, plain=not visual)
    # every reply, with what the person wrote
    if replies:
        wr = wb.create_sheet('Replies')
        _sheet_title(wr, 'Replies', sub + '  ·  everyone who wrote back within 7 days of a delivered message')
        _table(wr, 4, 1, ['Name', 'Phone number', 'Campaign', 'Message sent', 'Replied', 'Minutes after', 'What they wrote', 'Contact status'],
               [[x['name'], x['phone'], x['campaign_name'], local(x['sent_at'], tz), local(x['replied_at'], tz), x['after_minutes'], x['text'], x['contact_status'].replace('_', ' ')] for x in replies],
               formats={5: '#,##0'}, widths={0: 24, 1: 18, 2: 26, 3: 18, 4: 18, 5: 12, 6: 60, 7: 14}, plain=not visual)
    # best times
    ws8 = wb.create_sheet('Best times')
    _sheet_title(ws8, 'Best times to send', sub + '  ·  % of delivered messages that were read, by weekday and hour you sent (blank = fewer than 5 delivered)')
    hm = rep['heatmap']
    ws8.column_dimensions['A'].width = 14
    for h in range(24): _put(ws8, 4, 2 + h, f'{h:02d}', bold=True, align='center'); ws8.column_dimensions[get_column_letter(2 + h)].width = 6
    for wd in range(7):
        _put(ws8, 5 + wd, 1, DAYS[wd], bold=True)
        for h in range(24):
            d = hm['delivered'][wd][h]
            if d >= 5: _put(ws8, 5 + wd, 2 + h, hm['read'][wd][h] / d, number_format='0%', align='center')
    if visual: _color_scale(ws8, 'B5:Y11', '#ffffff', GREEN)
    _put(ws8, 13, 1, 'Messages sent per slot', bold=True, size=13, color=GREEN)
    for h in range(24): _put(ws8, 14, 2 + h, f'{h:02d}', bold=True, align='center')
    for wd in range(7):
        _put(ws8, 15 + wd, 1, DAYS[wd], bold=True)
        for h in range(24):
            if hm['attempted'][wd][h]: _put(ws8, 15 + wd, 2 + h, hm['attempted'][wd][h], align='center')
    if visual: _color_scale(ws8, 'B15:Y21', '#ffffff', '#5fae86')
    # one campaign in detail
    if camp:
        ws9 = wb.create_sheet('Campaign detail')
        c = camp['campaign']
        _sheet_title(ws9, c['name'], f"{c['template']} · audience: {c['audience']} · {c['repeat']}")
        k = camp['kpis']; csrc = camp.get('clicks_source') or 'own'
        shared = (camp.get('meta') or {}).get('shared') if csrc == 'meta' else (camp.get('ga4') or {}).get('shared') if csrc == 'ga4' else False
        clickrow = [CLK(csrc), None, None] if csrc == 'none' else [CLK(csrc) + (' (estimate)' if shared else ''), k['clicks'], k['click_rate']]
        r0 = _table(ws9, 4, 1, ['Measure', 'Number', 'Rate'], [['Sent', k['attempted'], None], ['Delivered', k['delivered'], k['delivery_rate']], ['Read', k['read'], k['read_rate']], ['Replied', k['replied'], k['reply_rate']],
                                                              clickrow, ['Failed', k['failed'], k['fail_rate']]], formats={1: '#,##0', 2: '0.0%'}, plain=not visual)
        tl_clicks = csrc != 'none' and not camp['timeline'].get('clicks_hidden')
        r1 = _table(ws9, r0 + 2, 1, ['When', 'Sent', 'Read', 'Replied'] + ([CLK(csrc)] if tl_clicks else []),
                    [[p['at'][:16].replace('T', ' '), p['sent'], p['read'], p['replied']] + ([p['clicks']] if tl_clicks else []) for p in camp['timeline']['points']], plain=not visual)
        cbtn = (camp.get('meta') or {}).get('buttons') or []
        if csrc == 'meta' and cbtn:
            _put(ws9, r1 + 1, 1, 'Buttons in this message (counted by Meta)', bold=True, size=13, color=GREEN)
            _table(ws9, r1 + 2, 1, ['Button', 'What it does', 'Taps'], [[b['label'], 'Opens a link' if b['kind'] == 'link' else 'Quick reply', b['clicks']] for b in cbtn], formats={2: '#,##0'}, plain=not visual)
        _table(ws9, 4, 7, ['Send', 'Sent', 'Delivered', 'Read', 'Replied', 'Failed'], [[local(r['run'], tz), r['attempted'], r['delivered'], r['read'], r['replied'], r['failed']] for r in camp['runs']], plain=not visual)
    # messages
    ws10 = wb.create_sheet('Messages')
    _sheet_title(ws10, 'Every message', sub + (f'  ·  {num(len(rows))} messages' if rows else ''))
    mhead = MESSAGE_HEAD + ([CLICK_HEAD] if src == 'own' else [])
    _table(ws10, 4, 1, mhead, message_rows(rows, tz, src == 'own'), widths={0: 26, 1: 17, 2: 28, 3: 16, 4: 40, 5: 17, 6: 17, 7: 17, 8: 9, 9: 11}, plain=not visual, zebra=visual)
    ws10.freeze_panes = 'A5'
    if rows: ws10.auto_filter.ref = f'A4:{get_column_letter(len(mhead))}{4 + len(rows)}'
    # numbers that failed, for a clean-up
    failed = reports.unique_failed_rows(rows, bool(rep['filters'].get('campaign')))
    ws11 = wb.create_sheet('Failed numbers')
    _sheet_title(ws11, 'Numbers that failed', sub + f'  ·  {num(len(failed))} different numbers, newest failure each  ·  check these before messaging them again')
    _table(ws11, 4, 1, ['Name', 'Phone number', 'Campaign', 'Reason', 'When'], [[r['name'], r['phone'], r['campaign'], r['reason'], local(r['sent_at'], tz)] for r in failed], widths={0: 26, 1: 17, 2: 28, 3: 50, 4: 17}, plain=not visual)
    if visual: _xlsx_charts(wb, ws, ws2, ws3, ws5, len(drows), len(crow), len(rep['failures']), rep, note_row + 2)
    for sheet in wb.worksheets:
        if sheet.title in ('Overview', 'Summary'): sheet.sheet_properties.tabColor = GREEN.lstrip('#').upper()
        sheet.page_setup.orientation = 'landscape'; sheet.page_setup.fitToWidth = 1; sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
    out = io.BytesIO(); wb.save(out); return out.getvalue()


def _xlsx_charts(wb, overview, over_time, camps, problems, n_days, n_camps, n_fail, rep, start_row):
    if n_days:
        ch = LineChart(); ch.title = 'Messages over time'; ch.height, ch.width = 8.5, 21
        data = Reference(over_time, min_col=2, max_col=4, min_row=4, max_row=4 + n_days)
        ch.add_data(data, titles_from_data=True); ch.set_categories(Reference(over_time, min_col=1, min_row=5, max_row=4 + n_days))
        for s, col in zip(ch.series, (C_SENT, C_DELIVERED, C_READ)): _series_style(s, col, line=True)
        ch.y_axis.title = None; ch.legend.position = 'b'; ch.x_axis.number_format = 'd mmm'; ch.y_axis.majorGridlines.spPr = GraphicalProperties(); ch.y_axis.majorGridlines.spPr.line.solidFill = 'E3E9E3'
        ch.x_axis.delete = False; ch.y_axis.delete = False
        overview.add_chart(ch, f'A{start_row}')
    k = rep['kpis']['cur']
    if k['attempted']:
        mix = [('Read', k['read']), ('Delivered, not read', k['delivered'] - k['read']), ('On the way', k['on_the_way']), ('Failed attempts', k['failed_messages'])]
        r0 = 4; col0 = 8
        overview.cell(row=r0, column=col0, value='Chart data: outcome').font = _font(bold=True, color='76847D'); overview.cell(row=r0, column=col0 + 1, value='Messages').font = _font(bold=True, color='76847D')
        for i, (n, v) in enumerate(mix, 1): overview.cell(row=r0 + i, column=col0, value=n); overview.cell(row=r0 + i, column=col0 + 1, value=max(0, v))
        overview.column_dimensions['H'].width = 24
        pie = PieChart(); pie.title = 'Where your messages ended up'; pie.height, pie.width = 8.5, 10
        pie.add_data(Reference(overview, min_col=col0 + 1, min_row=r0, max_row=r0 + len(mix)), titles_from_data=True); pie.set_categories(Reference(overview, min_col=col0, min_row=r0 + 1, max_row=r0 + len(mix)))
        from openpyxl.chart.series import DataPoint
        for i, col in enumerate((C_READ, C_DELIVERED, C_SENT, C_FAILED)):
            pt = DataPoint(idx=i); pt.graphicalProperties = GraphicalProperties(solidFill=col.lstrip('#').upper()); pie.series[0].dPt.append(pt)
        pie.dataLabels = DataLabelList(); pie.dataLabels.showPercent = True; pie.dataLabels.showVal = False; pie.dataLabels.showCatName = False; pie.dataLabels.showSerName = False; pie.dataLabels.showLeaderLines = False
        overview.add_chart(pie, f'A{start_row + 19}')
    if n_camps:
        bc = BarChart(); bc.type = 'bar'; bc.title = 'Read rate by campaign'; bc.height, bc.width = 8.5, 14
        top = min(n_camps, 12)
        bc.add_data(Reference(camps, min_col=9, min_row=4, max_row=4 + top), titles_from_data=True); bc.set_categories(Reference(camps, min_col=1, min_row=5, max_row=4 + top))
        _series_style(bc.series[0], C_READ); bc.legend = None; bc.y_axis.number_format = '0%'; bc.y_axis.scaling.min = 0; bc.y_axis.scaling.max = 1; bc.x_axis.delete = False; bc.y_axis.delete = False; bc.gapWidth = 60
        camps.add_chart(bc, 'Q4')
    if n_fail:
        fb = BarChart(); fb.type = 'bar'; fb.title = 'Why messages failed'; fb.height, fb.width = 8, 16
        top = min(n_fail, 8)
        fb.add_data(Reference(problems, min_col=2, min_row=4, max_row=4 + top), titles_from_data=True); fb.set_categories(Reference(problems, min_col=1, min_row=5, max_row=4 + top))
        _series_style(fb.series[0], C_FAILED); fb.legend = None; fb.x_axis.delete = False; fb.y_axis.delete = False; fb.gapWidth = 60
        problems.add_chart(fb, 'G4')


# ---------- PDF ----------

class _Layout:
    """Keeps track of the page and the next free line, and starts a new page when something does not fit."""
    def __init__(self, pdf, head, landscape=False):
        self.pdf, self.head, self.landscape = pdf, head, landscape
        self.p = None; self.y = 0; self.new()

    def new(self):
        self.p = self.pdf.page(self.landscape); self.m = 40; self.W = self.p.w - 2 * self.m
        self.y = self.m
        self.head(self.p, self); return self

    def need(self, h):
        if self.y + h > self.p.h - 50: self.new()


def _kpi_tile(p, x, y, w, h, label, value, sub, change, accent):
    p.rect(x, y, w, h, fill='#ffffff', stroke=LINE, radius=8)
    p.rect(x, y + 12, 3, h - 24, fill=accent)
    p.text(x + 14, y + 20, label.upper(), 7.5, True, MUTED)
    p.text(x + 14, y + 46, value, 22, True, INK)
    p.text(x + 14, y + 62, sub, 8, False, MUTED, max_w=w - 28)
    if change:
        good = change.startswith('+') and label not in ('Failed',) or change.startswith('-') and label == 'Failed'
        bad = change.startswith('-') and label != 'Failed' or change.startswith('+') and label == 'Failed'
        col = '#0b7a3b' if good else '#a84d3d' if bad else MUTED
        p.text(x + w - 12, y + 20, change.replace('-', '–') + ' vs before', 7.5, False, col, align='r')


def _axis_max(v):
    if v <= 0: return 1
    import math
    mag = 10 ** math.floor(math.log10(v)); n = v / mag
    return (1 if n <= 1 else 2 if n <= 2 else 5 if n <= 5 else 10) * mag


def _line_chart(p, x, y, w, h, labels, series, title):
    """series: [(name, colour, values)]. Hairline grid, 2 pt lines, an end dot, legend underneath."""
    p.text(x, y + 10, title, 10, True, INK)
    top, left, bottom = y + 28, x + 34, y + h - 34
    ph, pw = bottom - top, w - 34 - 6
    vmax = _axis_max(max([max(v) if v else 0 for _, _, v in series] + [1]))
    for i in range(5):
        gy = top + ph * i / 4
        p.line(left, gy, left + pw, gy, LINE, 0.5)
        p.text(left - 6, gy + 3, f'{int(vmax * (4 - i) / 4):,}', 7.5, False, MUTED, align='r')
    n = len(labels)
    if n:
        step = max(1, n // 7)
        for i in range(0, n, step):
            cx = left + (pw * i / (n - 1) if n > 1 else pw / 2)
            p.text(cx, bottom + 12, labels[i], 7.5, False, MUTED, align='c')
        for name, col, vals in series:
            pts = [(left + (pw * i / (n - 1) if n > 1 else pw / 2), bottom - ph * v / vmax) for i, v in enumerate(vals)]
            p.path(pts, col, 1.8)
            if pts: p.circle(pts[-1][0], pts[-1][1], 3, fill=col, stroke='#ffffff', lw=1.2)
    lx = left
    for name, col, _ in series:
        p.rect(lx, bottom + 24, 10, 3, fill=col); p.text(lx + 14, bottom + 29, name, 8, False, INK); lx += 22 + minipdf.text_width(name, 8) + 14


def _funnel(p, x, y, w, rep):
    k = rep['kpis']['cur']; steps = [('Sent', k['attempted'], None, C_SENT), ('Delivered', k['delivered'], k['delivery_rate'], C_DELIVERED), ('Read', k['read'], k['read_rate'], C_READ), ('Replied', k['replied'], k['reply_rate'], C_REPLIED)]
    p.text(x, y + 10, 'From sent to replied', 10, True, INK)
    top = max(1, k['attempted']); yy = y + 24; bar_w = w - 130
    for name, v, r, col in steps:
        p.text(x, yy + 10, name, 9, False, INK)
        p.rect(x + 62, yy + 2, bar_w, 12, fill='#eef2ee', radius=3)
        p.rect(x + 62, yy + 2, max(2, bar_w * v / top) if v else 0, 12, fill=col, radius=3)
        p.text(x + w, yy + 10, f"{num(v)}" + (f"  ·  {pct(r)}" if r is not None else ''), 9, True, INK, align='r')
        yy += 22
    return yy


def _heatmap(p, x, y, w, rep):
    hm = rep['heatmap']; p.text(x, y + 10, 'Best times to send', 10, True, INK)
    p.text(x, y + 22, 'Share of delivered messages that were read, by the day and hour they were sent. Empty = fewer than 5 delivered.', 8, False, MUTED)
    cw = (w - 56) / 24; ch = 14; top = y + 44
    for h in range(0, 24, 2): p.text(x + 56 + cw * h + cw / 2, top - 4, f'{h:02d}', 7, False, MUTED, align='c')
    for wd in range(7):
        p.text(x, top + wd * (ch + 2) + 10, DAYS[wd][:3], 8, False, INK)
        for h in range(24):
            d = hm['delivered'][wd][h]
            colr = '#f1f4f1'
            if d >= 5: colr = minipdf.mix('#eaf4ee', GREEN, min(1, hm['read'][wd][h] / d))
            p.rect(x + 56 + cw * h + 0.8, top + wd * (ch + 2), cw - 1.6, ch, fill=colr, radius=2)
    return top + 7 * (ch + 2) + 6


def _table_pdf(lay, head, rows, widths, aligns=None, size=8, row_h=15, title=None, bars=None, wrap_cols=()):
    """A table that carries on to the next page. widths are shares of the usable width. bars={col index: colour} draws a small bar behind a 0..1 rate.
    Columns in wrap_cols continue on a second and third line instead of being cut short."""
    tot = sum(widths); cw = [lay.W * w / tot for w in widths]; aligns = aligns or ['l'] * len(head)
    if title:
        lay.need(40); lay.p.text(lay.m, lay.y + 10, title, 10, True, INK); lay.y += 18
    def header():
        pp = lay.p; pp.rect(lay.m, lay.y, lay.W, row_h + 2, fill='#e8efe9', radius=3); xx = lay.m
        for h, w, a in zip(head, cw, aligns):
            pp.text(xx + (w - 5 if a == 'r' else 5), lay.y + 11, h, size, True, INK, align=a, max_w=w - 8); xx += w
        lay.y += row_h + 4
    lay.need(row_h * 3); header()
    lead = size * 1.3
    for i, r in enumerate(rows):
        cells = []
        for j, (v, w) in enumerate(zip(r, cw)):
            v = '' if v is None else v
            cells.append(minipdf.wrap(v, size, w - 10, max_lines=3) if j in wrap_cols and isinstance(v, str) else None)
        lines = max([len(c) for c in cells if c] + [1]); h = row_h if lines == 1 else lines * lead + 5
        if lay.y + h > lay.p.h - 50:
            lay.new(); header()
        pp = lay.p
        if i % 2: pp.rect(lay.m, lay.y - 1, lay.W, h, fill='#f8faf8')
        xx = lay.m
        for j, (v, w, a) in enumerate(zip(r, cw, aligns)):
            if bars and j in bars and isinstance(v, (int, float)) and not isinstance(v, bool):
                pp.rect(xx + 4, lay.y + 2, (w - 8) * min(1, max(0, v)), row_h - 7, fill=minipdf.mix('#ffffff', bars[j], 0.28), radius=2)
                v = pct(v)
            if cells[j]:
                for n, line in enumerate(cells[j]): pp.text(xx + 5, lay.y + 10 + n * lead, line, size, False, INK)
            else:
                pp.text(xx + (w - 5 if a == 'r' else 5), lay.y + 10, v if v is not None else '', size, False, INK, align=a, max_w=w - 8)
            xx += w
        lay.y += h
    lay.y += 8


def _pdf_head(business, rep, camp_name, visual):
    def head(p, lay):
        p.rect(0, 0, p.w, 6, fill=GREEN)
        if lay.pdf.pages and lay.pdf.pages[0] is p:
            p.rect(lay.m, lay.m - 6, 22, 22, fill=GREEN, radius=6); p.text(lay.m + 11, lay.m + 10, 'v', 14, True, LIME, align='c')
            p.text(lay.m + 32, lay.m + 8, 'verdant', 11, True, GREEN)
            p.text(lay.m, lay.m + 44, f'{business} · messaging report', 20, True, INK)
            p.text(lay.m, lay.m + 62, period_text(rep), 10, False, MUTED)
            f = filter_text(rep, camp_name)
            lay.y = lay.m + 76
            if f: p.text(lay.m, lay.y + 8, f, 9, False, MUTED); lay.y += 14
            lay.y += 10
        else:
            p.text(lay.m, lay.m + 8, f'{business} · messaging report', 9, True, GREEN); p.text(p.w - lay.m, lay.m + 8, period_text(rep), 9, False, MUTED, align='r')
            p.line(lay.m, lay.m + 16, p.w - lay.m, lay.m + 16, LINE, 0.6); lay.y = lay.m + 30
    return head


def _footer(p, i, total):
    p.text(p.w / 2, p.h - 22, f'Generated by Verdant on {datetime.now().strftime("%d %b %Y, %H:%M")}  ·  page {i} of {total}', 7.5, False, MUTED, align='c')


def pdf_bytes(kind, rep, rows, camp, business, tz):
    visual = kind == 'visual'
    camp_name = camp['campaign']['name'] if camp else None
    pdf = minipdf.Pdf(f'{business} messaging report', business); pdf.footer = _footer
    lay = _Layout(pdf, _pdf_head(business, rep, camp_name, visual), landscape=not visual)
    p = lay.p; k = rep['kpis']['cur']; src = click_source(rep)
    if not rep['has_data']:
        p.text(lay.m, lay.y + 20, 'No messages were sent in this period.', 12, False, MUTED); return pdf.render()
    kp = kpi_list(rep); accents = [C_SENT, C_DELIVERED, C_READ, C_REPLIED, C_CLICKS, C_FAILED]
    if visual:
        gap = 10; tw = (lay.W - 2 * gap) / 3; th = 78
        for i, (n, v, r, ch, hint) in enumerate(kp):
            x = lay.m + (i % 3) * (tw + gap); y = lay.y + (i // 3) * (th + gap)
            sub = f'{pct(r)} of {KPI_BASE[n]}' if r is not None else ('not counted yet' if n in ('Link clicks', 'Link visits') else 'handed to WhatsApp')
            _kpi_tile(p, x, y, tw, th, n, numd(v), sub, ch, accents[i])
        lay.y += 2 * (th + gap) + 4
        if rep['insights']:
            lay.need(30 + 15 * len(rep['insights'])); p = lay.p
            p.text(lay.m, lay.y + 10, 'What stands out', 10, True, INK); lay.y += 18
            for i in rep['insights']:
                col = {'good': '#0b7a3b', 'warn': '#a84d3d'}.get(i['tone'], MUTED)
                p.circle(lay.m + 4, lay.y + 5, 2.5, fill=col)
                lay.y = p.paragraph(lay.m + 14, lay.y, i['text'], 9, lay.W - 14, INK, leading=12.5) + 3
            lay.y += 6
        lay.need(150); p = lay.p
        _line_chart(p, lay.m, lay.y, lay.W, 170, [nice_label(d['date'], rep['period']['granularity']) for d in rep['daily']],
                    [('Sent', C_SENT, [d['attempted'] for d in rep['daily']]), ('Delivered', C_DELIVERED, [d['delivered'] + d['read'] for d in rep['daily']]), ('Read', C_READ, [d['read'] for d in rep['daily']])],
                    'Messages over time' + (' (per week)' if rep['period']['granularity'] == 'week' else ''))
        lay.y += 182
        lay.need(130); p = lay.p
        lay.y = _funnel(p, lay.m, lay.y, lay.W, rep) + 12
        if camp:
            lay.need(190); p = lay.p
            pts = camp['timeline']['points']
            _line_chart(p, lay.m, lay.y, lay.W, 170, [nice_label(x['at'][:10], 'day') if camp['timeline']['unit'] == 'day' else x['at'][11:16] for x in pts],
                        [('Sent', C_SENT, [x['sent'] for x in pts]), ('Read', C_READ, [x['read'] for x in pts]), ('Replied', C_REPLIED, [x['replied'] for x in pts])], 'This campaign over time')
            lay.y += 182
        if k['attempted']:
            lay.need(150); p = lay.p
            lay.y = _heatmap(p, lay.m, lay.y, lay.W, rep) + 10
    else:
        _table_pdf(lay, ['Measure', 'Number', 'Rate', 'Change vs previous period'], [[n, numd(v), pct(r) if r is not None else '', ch] for n, v, r, ch, _ in kp], [3, 1.5, 1.5, 3], ['l', 'r', 'r', 'r'], title='Key numbers', size=9, row_h=17)
    g_sp = rep.get('spend') or {}
    if g_sp.get('on'):
        _table_pdf(lay, ['Spent on messages', 'Amount', 'Messages', 'Change vs previous period'], [[r_[0], money(r_[1]), numd(r_[2]), r_[3]] for r_ in _spend_rows(g_sp)], [4.5, 1.8, 1.6, 3], ['l', 'r', 'r', 'r'], title='Spent on messages', size=9, row_h=17)
        est = sorted([c for c in rep['campaigns'] if (c.get('cost') or 0) > 0], key=lambda x: -x['cost'])[:12]
        if est and not g_sp.get('estimate_only'):
            _table_pdf(lay, ['Campaign', 'Delivered', 'Estimated cost'], [[c['name'], num(c['delivered']), money(c['cost'])] for c in est], [5.5, 1.6, 2], ['l', 'r', 'r'], title='Estimated cost per campaign', size=8, row_h=15)
        lay.need(30); lay.y = lay.p.paragraph(lay.m, lay.y, SPEND_NOTE, 7.5, lay.W, MUTED) + 8
    # campaigns
    if rep['campaigns']:
        def _cc(c): return ('~' if src in ('meta', 'ga4') and c.get('clicks_shared') else '') + num(c['clicks'])
        rows_c = [[c['name'], c['audience'], num(c['attempted']), c['delivery_rate'], c['read_rate'], num(c['replied'])] + ([_cc(c)] if src != 'none' else []) + [num(c['failed'])] for c in rep['campaigns'][:25 if visual else 200]]
        _table_pdf(lay, ['Campaign', 'Audience', 'Sent', 'Delivered', 'Read', 'Replied'] + ([('Visits' if src == 'ga4' else 'Clicks')] if src != 'none' else []) + ['Failed'], rows_c, [4.2, 2.6, 1, 1.5, 1.5, 1] + ([1] if src != 'none' else []) + [1], ['l', 'l', 'r', 'l', 'l', 'r'] + (['r'] if src != 'none' else []) + ['r'],
                   title='Campaigns' + (f' (first 25 of {len(rep["campaigns"])})' if visual and len(rep['campaigns']) > 25 else ''), bars={3: C_DELIVERED, 4: C_READ})
    if rep['failures']:
        _table_pdf(lay, ['What happened', 'Numbers', 'What to do'], [[f['title'], num(f['count']), f['advice'] or '–'] for f in rep['failures'][:12]], [3.5, 1.4, 7], ['l', 'r', 'l'], title='Delivery problems', size=8, row_h=16, wrap_cols=(0, 2))
    if rep['lists']:
        lc = src == 'own'
        _table_pdf(lay, ['List', 'Sent', 'Delivered', 'Read', 'Replied'] + (['Clicks'] if lc else []) + ['Failed'], [[l['name'], num(l['attempted']), l['delivery_rate'], l['read_rate'], num(l['replied'])] + ([num(l['clicks'])] if lc else []) + [num(l['failed'])] for l in rep['lists'][:15]],
                   [4, 1, 1.5, 1.5, 1] + ([1] if lc else []) + [1], ['l', 'r', 'l', 'l', 'r'] + (['r'] if lc else []) + ['r'], title='Lists', bars={2: C_DELIVERED, 3: C_READ})
    m = (rep['links'].get('meta') or {}) if src == 'meta' else {}
    g = (rep['links'].get('ga4') or {}) if src == 'ga4' else {}
    if g.get('pages'):
        _table_pdf(lay, ['Page', 'Visits', 'People', 'Campaigns linking to it'], [[x['page'], num(x['visits']), num(x['people']), ', '.join(x['campaigns']) or '–'] for x in g['pages'][:15]],
                   [5.4, 1.2, 1.2, 4.6], ['l', 'r', 'r', 'l'], title='Visits by page (Google Analytics)', wrap_cols=(0, 3))
    if m.get('buttons'):
        _table_pdf(lay, ['Template', 'Button', 'What it does', 'Taps', 'People'], [[b['template'], b['label'], 'Opens a link' if b['kind'] == 'link' else 'Quick reply', num(b['clicks']), num(b['people'])] for b in m['buttons'][:15]],
                   [4, 3.4, 2.2, 1, 1], ['l', 'l', 'l', 'r', 'r'], title='Button taps (counted by Meta)', wrap_cols=(0, 1))
    if m.get('templates'):
        _table_pdf(lay, ['Template', 'Messages', 'Delivered', 'Link taps', 'People', 'Click rate'], [[t['name'], num(t['sent']), num(t['delivered']), num(t['clicks']), num(t['people']), pct(t['rate'])] for t in m['templates'][:15]],
                   [4.4, 1.3, 1.3, 1.3, 1.2, 1.4], ['l', 'r', 'r', 'r', 'r', 'r'], title='Link taps by template', wrap_cols=(0,))
    if src == 'own' and rep['links']['tracked']:
        _table_pdf(lay, ['Campaign', 'Link', 'Sent', 'Clicked by', 'Click rate', 'Clicks'], [[t['campaign_name'], (t['label'] + ': ' if t['label'] else '') + t['url'], num(t['sent']), num(t['clickers']), pct(t['rate']), num(t['clicks'])] for t in rep['links']['tracked'][:15]],
                   [3, 5.4, 1, 2.2, 1.5, 1.1], ['l', 'l', 'r', 'r', 'r', 'r'], title='Link clicks', wrap_cols=(1,))
    if rep['engaged']:
        if src == 'own':
            _table_pdf(lay, ['Name', 'Phone number', 'Replies', 'Link clicks', 'Campaigns'], [[e['name'] or '(no name)', e['phone'], num(e['replied']), num(e['clicks']), num(e['campaigns'])] for e in rep['engaged']], [4, 3, 1, 1.2, 1.2], ['l', 'l', 'r', 'r', 'r'], title='People who replied or clicked')
        else:
            _table_pdf(lay, ['Name', 'Phone number', 'Replies', 'Campaigns'], [[e['name'] or '(no name)', e['phone'], num(e['replied']), num(e['campaigns'])] for e in rep['engaged']], [4, 3, 1, 1.2], ['l', 'l', 'r', 'r'], title='People who replied')
    a = rep['audience']
    _table_pdf(lay, ['Your audience', 'Number'], [['People on your list', num(a['total'])], ['Opted in (can be messaged)', num(a['opted_in'])], ['Opted out', num(a['opted_out'])], ['New contacts in this period', num(a['new'])], ['Opted out in this period', num(a['left'])],
                                                    ['Messages received from customers', num(a['inbound'])], ['Different people who wrote to you', num(a['talkers'])]], [5, 1.5], ['l', 'r'], size=9, row_h=16)
    if kind == 'data' and rows:
        shown = rows[:MAX_PDF_ROWS]
        tr = message_rows(shown, tz, src == 'own')
        _table_pdf(lay, ['Name', 'Phone', 'Campaign', 'Status', 'Reason', 'Sent', 'Read', 'Replied'] + (['Clicks'] if src == 'own' else []),
                   [[r[0] or '(no name)', r[1], r[2], r[3], r[4], r[5], r[7], r[8]] + ([r[9] or ''] if src == 'own' else []) for r in tr], [3.2, 2.6, 3.4, 1.7, 4.2, 2.4, 2.4, 1.1] + ([1.1] if src == 'own' else []), size=7, row_h=13,
                   title=f'Every message' + (f' (the latest {num(MAX_PDF_ROWS)} of {num(len(rows))}; the Excel export has all of them)' if len(rows) > MAX_PDF_ROWS else f' ({num(len(rows))})'))
    lay.need(36)
    lay.p.paragraph(lay.m, lay.y, 'Replies count when someone writes back within 7 days. Read receipts exist only for people who have them switched on. ' + CLICK_NOTE[src], 7.5, lay.W, MUTED)
    return pdf.render()


def nice_label(iso, granularity):
    d = date.fromisoformat(iso[:10]); return f'{d.day} {d.strftime("%b")}'


def make(fmt, kind, rep, rows, camp, business, tz, replies=None):
    if fmt == 'xlsx': return xlsx_bytes(kind, rep, rows, camp, business, tz, replies)
    if fmt == 'pdf': return pdf_bytes(kind, rep, rows, camp, business, tz)
    raise ValueError('Choose Excel or PDF.')
