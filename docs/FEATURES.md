# Features

A tour of the screens and what each one is for. Everything here runs on your own computer.

## Dashboard
A summary of the active sending number: connection state, monthly usage (free service conversations used and paid message counts per billing category), and shortcuts to start a campaign.

## Contacts
- **Statuses.** Every person is *opted in*, *pending* (wrote to you but has not agreed to promotions) or *opted out*. Only opted-in people can ever be in an audience.
- **Import.** CSV or Excel up to 10,000 rows and 5 MB. The only required column is `phone`; optional columns are `name`, `group`, `consent` and `unsubscribed`. A review step shows invalid numbers, people without confirmed consent and duplicates before anything is saved. Duplicates are listed with tick boxes so you can choose which ones should be updated with the file's name and lists. Consent never changes through an update, and opted-out people cannot be updated.
- **Import history.** The last 30 imports are kept with their rows (imported, duplicate, needs attention) and can be searched and downloaded as CSV.
- **Add by hand.** One person at a time, with the same phone rules.
- **Lists.** Group people into lists (a person can be in several). One list can be chosen to receive everyone who writes to you for the first time. Deleting a list can optionally delete the people only in it; opted-out people are never deleted, so a later import cannot re-add them without the do-not-message flag.

Phone numbers are normalised to the Albanian `+355` format (`069…`, `00355…`, `355…` all become `+355…`).

## Conversations
Everything customers write back. Each chat shows whether the 24-hour reply window is open (free-form replies are only allowed inside it; outside it you must send an approved template). Tabs separate chats, people you messaged, and people who replied to a campaign within seven days of receiving it. Unread counts show on every sending number.

## Campaigns
- **Content.** An approved template (with its variables, header file and buttons filled in) or, for people inside the 24-hour window, free text.
- **Audience.** All contacts, a list, people who ever replied, or people who replied in the last 24 hours.
- **Schedule.** Draft, once, daily, weekly or monthly in the Tirana time zone. Monthly dates clamp to the last day of short months.
- **Sending.** A durable queue sends one message per second. A recipient can only be queued once per run. If the program restarts mid-send the request is marked *uncertain* and is not retried.
- **Testing.** A local preview of personalisation, and a "send test" to one number you control.
- **Control.** Edit drafts and scheduled campaigns, cancel queued sends, delete drafts, copy a finished campaign into a new one.

## Templates
Create message templates with body, footer, header (text, image, video, document, location), quick-reply, URL, phone and copy-code buttons, and variables. Verdant checks the rules before submitting, uploads sample files, shows approval status and the reason when one is rejected.

## Product catalogue
Load a catalogue by id, or import products from a file, a pasted list or product links. Pictures are cached locally. Build named product lists (up to 30 products) for messages.

## Counted links
When a public address is configured, links in a message can be swapped for short personal links on your own address. Each open is counted, bots and link previews are filtered out, and the visitor is redirected. Verdant can also read real visit numbers from a web-analytics property, matching visits to campaigns by the pages each campaign sent.

## Reports
Overview, Campaigns, Messages, Replies, Links and Spend tabs, for any period, filtered by campaign, list or test messages.
- **Replies.** Who answered which campaign, what they wrote and how long it took.
- **Links.** Visits per page and campaign (an estimate when several campaigns shared a page on the same day).
- **Spend.** What messages cost, per day and message type, read from the provider's pricing statistics. Per-campaign cost is an estimate (delivered messages × the average paid-message price) because billing is per message, not per campaign.
- **Export.** Excel (with charts) or PDF, as visuals or raw data.
- **Help.** An (i) explanation next to every figure.

## Sending limit
A meter shows the slots left in the rolling 24 hours (one per person you started a conversation with using a template). The limit is read from the provider and can be set by hand. You can see who holds each slot, what scheduled campaigns are expected to get through, and a deliverability score per campaign. People blocked by the limit are collected so you can export them to Excel or make a list.

## Multiple sending numbers
Add more numbers under Settings. Each has its own database file (`sender-<name>.db`), so contacts, lists, conversations and campaigns never mix. They share the access token and webhook secrets of the first number, and incoming webhook events are routed to the right number by phone number id.

## Appearance
Light, dark, five text sizes, and Pink Mode. Reports use a glass style in every theme.
