# Architecture

## Overview

```
Browser (public/*.js, style.css)
   │  JSON over HTTP on 127.0.0.1:8787, session cookie
   ▼
server.py  ── ThreadingHTTPServer + Handler
   │          ├─ /api/*       authenticated JSON routes
   │          ├─ /webhook     public, HMAC-verified events from the provider
   │          ├─ /l/<code>    public counted-link redirect
   │          └─ static files from an explicit whitelist
   │
   ├─ worker thread: sending queue (1 msg/s) + periodic syncs (spend, link stats)
   ├─ SQLite: data/verdant.db and data/sender-<id>.db
   └─ outbound HTTPS: provider cloud API, optional web-analytics API
```

There are no third-party Python packages except `openpyxl` (Excel files) and `tzdata` (time zones). The HTTP server, the PDF writer (`minipdf.py`), the request signing for the analytics service (`ga4.py`) and the template parser (`tpl.py`) are written against the standard library.

## Modules

| File | Responsibility |
|---|---|
| `server.py` | Database schema and migrations, settings, phone normalisation, import parsing, provider API wrapper (`graph`), sending queue (`tick`, `worker`), webhook handling, conversations, lists, catalogue, link tracker, every HTTP route. |
| `tpl.py` | Describes approved templates (what variables, buttons and files they need), builds the payload to send one, builds the payload to create one. |
| `reports.py` | All report maths: period handling, totals, per-day series, campaign detail, replies, message pages. |
| `reports_export.py` | Builds the Excel workbook (with charts) and the PDF from a report. |
| `minipdf.py` | A tiny PDF writer used by the export. |
| `ga4.py` | Reads visit data from a web-analytics property with a service-account key, attributes visits to campaigns. |
| `buttonclicks.py` | Stores and parses the provider's own per-template button-click statistics. |
| `spend.py` | Stores and parses the provider's daily pricing statistics. |
| `limit.py` | Reads the delivery log to work out used slots, forecasts, blocked people and deliverability scores. |
| `public/app.js` | The single-page app: navigation, contacts, campaigns, templates, conversations, settings, modals. |
| `public/reports.js` | The Reports screens and charts (plain SVG, no chart library). |
| `public/limit.js` | The sending-limit meter, slots view, blocked-contacts page and campaign score. |
| `public/pink.js` | Pink Mode text dictionary and theme transition. |
| `public/birthday.js/css` | A self-contained yearly surprise screen that only appears on one date. |

## Data model (per sending number)

`settings` · `contacts` · `lists` / `list_members` · `campaigns` · `deliveries` · `messages` · `links` / `link_clicks` · `catalog_items` / `product_lists` · `import_runs` / `import_rows` · `spend_daily` · `ga4_visits` / `ga4_templates` · `deleted_contacts` · `media_cache`.

The main sender uses `verdant.db`. Extra senders are listed in the main database's `senders` setting and each gets `sender-<id>.db`. A request chooses its sender with the `X-Sender` header or `?s=` query parameter; a thread-local (`CTX.db`) points all database calls at that file. Shared credentials (`SHARED_KEYS`) fall back to the main database.

## Sending and consent rules

1. A scheduled campaign becomes `deliveries` rows (`queued`), unique per campaign, run and contact.
2. The worker takes one queued row per second. Opted-out or unconsented contacts are skipped at that moment, not only when the audience was built.
3. Free-text messages are only sent while the contact's 24-hour window is open and their latest message was not an opt-out.
4. The row moves to `sending`, the provider is called, then it becomes `accepted` (or `failed` with the provider's reason). If the process dies in between, the row becomes `uncertain` on the next start and is never retried.
5. Webhook status events move the row forward through `sent`, `delivered`, `read` (never backwards) and record when.

## Webhook

`GET /webhook` answers the provider's verification handshake when the verify token matches. `POST /webhook` first checks the `X-Hub-Signature-256` HMAC against the saved app secret and rejects everything else. Inbound messages are saved, opt-out words mark the contact opted out, unknown senders become *pending* contacts, and status events update deliveries.

## Security model

- Binds to `127.0.0.1` only; expose just `/webhook` publicly.
- Single owner, one password (scrypt hash), `HttpOnly; SameSite=Strict` session cookie, rate-limited login.
- Write requests must be JSON and same-origin.
- `/api/state` never returns the token, app secret, verify token, password hash or analytics key.
- A strict Content-Security-Policy (`script-src 'self'`) and `nosniff` on every response.
- Catalogue pictures are only fetched from public addresses, never from private networks, with redirect and size limits.
- Logs never contain tokens, secrets or message text, and phone numbers are masked.

## Front-end build

`public/style.css` is one hand-maintained stylesheet with scoped blocks for light, dark, the glass report style and Pink Mode (every Pink rule is under `:root[data-theme=pink]`). Every `font-size` is written as `calc(Npx * var(--ts))` so the text-size setting reaches everything; a test enforces this. New static files must be added to the `files` whitelist in `server.py`.

## Tests

`tests/test_app.py` (about 440 tests) covers import parsing, consent and opt-out, the sending queue and its failure modes, webhook signatures, templates, lists, reports and exports, the analytics and spend calculations, theme rules and the security checks. All provider and analytics calls are replaced by fakes.
