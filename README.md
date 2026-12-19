# Verdant

A self-hosted workspace for sending and managing business messages to your customers, built for small businesses that want to stay in control of their own data.

Verdant runs on one computer you own. It is a small web app (Python on the server, plain HTML/CSS/JavaScript in the browser) that you open at `http://127.0.0.1:8787`. There is no subscription, no hosted backend and no third-party database: contacts, conversations and reports live in SQLite files on your own disk. The only things it talks to are the messaging provider's cloud API (to send and receive messages) and, optionally, a web-analytics service (to count visits to the links you send).

## What it does

- **Contacts and lists.** Import people from CSV or Excel, add them by hand, group them into lists, and track each person's consent (opted in, pending, opted out). Duplicates are caught inside the file and against what you already have. Every import is kept in an import history you can review and download.
- **Campaigns.** Write a message once and send it to a list, to everyone who replied, or to everyone who wrote in the last 24 hours. Send now or schedule it once, daily, weekly or monthly. Sending is one message per second through a durable queue.
- **Message templates.** Create templates with headers (image, video, document, location), buttons and variables, submit them for approval, and sync their approval status back.
- **Conversations.** An inbox of everything customers write back, with the 24-hour reply window shown, a Replies tab for people who answered a campaign, and quick replies.
- **Opt-out handling.** Messages such as STOP or an equivalent word in another language mark the person as opted out immediately. Opted-out people are never in an audience and are checked again just before every send.
- **Product catalogue.** Load a product catalogue (or import a file or a pasted list) and build product lists to attach to messages.
- **Counted links.** Links in a message can be replaced with short personal links so Verdant can count who opened them. If you connect a web-analytics property it also reads real visit numbers from there.
- **Reports.** Overview, campaigns, messages, replies, link visits and spend, for any date range, with plain-language explanations next to every number. Export everything to Excel or PDF.
- **Sending limit.** A meter shows how many of the provider's rolling 24-hour conversation slots are left, who holds them, who was blocked by the limit, and how well each campaign got through.
- **Several sending numbers.** One installation can manage more than one business number. Each number has its own database, contacts and settings; the credentials are shared.
- **Look and feel.** Light and dark themes, adjustable text size, a liquid-glass reports design, and a hidden **Pink Mode** (see [docs/PINK-MODE.md](docs/PINK-MODE.md)).

See [docs/FEATURES.md](docs/FEATURES.md) for a full walk-through and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how it is built.

## Download for Windows

Grab the installer from the [latest release](https://github.com/noelkasemi/verdant/releases/latest) (`Verdant-Setup-<version>.exe`) and run it. It installs for your user only, needs no administrator rights and no Python, and opens Verdant in its own window. Your data is kept in `%APPDATA%\\Verdant\\data` and an uninstall leaves it alone.

The installer is **not code-signed yet**, so Windows SmartScreen may warn: choose *More info*, then *Run anyway*. The first time you open Verdant a short tutorial walks you through the password, connecting WhatsApp and the webhook (replay it from the sidebar). Closing the window stops Verdant, and campaigns only send while it is open.

To build the installer yourself: `npm install`, then `npm run dist` (output in `release/`; `npm run app` opens the window from source).

## Quick start

You need Python 3.11 or newer.

```bash
git clone <your-repo-url> verdant
cd verdant
python -m venv .venv
# Windows:  .venv\Scripts\activate        macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
python server.py
```

On Windows you can instead double-click `Start.cmd`, which creates the virtual environment, installs the two dependencies and starts the server.

Open `http://127.0.0.1:8787`. On the first visit you choose a workspace password (at least 12 characters). The app starts empty: no contacts, no campaigns, no invented numbers.

Then open **Settings** and enter the credentials listed in [docs/NEW-PC-CHECKLIST.md](docs/NEW-PC-CHECKLIST.md). That checklist is also exactly what you need when you move the project to another computer.

## On a phone

The same web app switches layouts automatically. Home, Chats, Campaigns and Contacts are along the bottom. Tap **More** for Templates, Reports, Settings, usage and the tour. In Contacts, open **Contact tools** for exports, blocked numbers and import history. In either editor, use **Preview** to check the message and **Edit** to return to your place.

The server still listens only on the host computer. On a phone, use an existing private, authenticated connection to that computer. The phone's own loopback address will not reach Verdant. Keep the dashboard private.

For a mobile regression check, install Playwright for Node and Chrome, then run `node tests/mobile.cjs` with Python and the app requirements available. Set `PYTHON` to the Python executable if needed. This launches a temporary localhost workspace with sample data and no sending worker.

## Configuration

Almost everything is configured inside the app (Settings page) and stored in the local database, not in files. Only two optional environment variables exist:

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8787` | Port the server listens on (always on `127.0.0.1`). |
| `VERDANT_DATA` | `./data` | Folder for the database files and uploaded media. |

## Tests

```bash
python -m unittest discover -s tests
```

The tests use temporary databases and faked responses from the provider, so no real message is ever sent and no network access is needed.

## Project layout

```
server.py            HTTP server, database, sending queue, webhook, every API route
tpl.py               Message template parsing and building
reports.py           Report calculations
reports_export.py    Excel and PDF export (uses minipdf.py for PDF)
ga4.py               Web-analytics link visits (signed service-account requests, pure Python)
buttonclicks.py        The provider's own button-click statistics
spend.py             Money spent on messages, per day and message type
limit.py             Rolling 24-hour sending limit, blocked people, deliverability scores
public/              Browser app: app.js, reports.js, limit.js, pink.js, birthday.js, style.css, ...
tests/test_app.py    The test suite
examples/            A sample product list for the import screen
docs/                Features, architecture, new-PC checklist, Pink Mode
```

## Safety notes

- The server only listens on `127.0.0.1`. To receive delivery updates and replies you must expose **only** the `/webhook` path to the internet (for example through a tunnel); keep the rest of the app private. Webhook calls are rejected unless their signature matches your saved app secret.
- Credentials are stored in the local database, **not encrypted**. Protect your computer account, use disk encryption if needed, and never put the `data/` folder in source control (it is already in `.gitignore`).
- Passwords are hashed with scrypt, login cookies are HttpOnly, wrong passwords are rate limited, and write requests from other origins are refused.
- Message requests whose outcome is uncertain (for example the connection dropped) are marked *uncertain* and are never retried automatically, so a customer cannot receive a message twice.

## Defaults you may want to change

Verdant was built for a business in Albania, so phone numbers are normalised to the `+355` format and schedules use the `Europe/Tirane` time zone. These are constants near the top of `server.py` (`TZ`) and in `normalize_phone`.
