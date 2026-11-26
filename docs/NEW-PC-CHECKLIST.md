# Setting Verdant up on a new computer

Short answer: cloning the repository gives you the **program**. You then re-enter your **access codes** in Settings and, if you want your old data, copy the `data/` folder. Nothing secret is stored in the repository.

## 1. Install

1. Install Python 3.11 or newer.
2. Clone the repository.
3. Install the two dependencies: `pip install -r requirements.txt` (or just double-click `Start.cmd` on Windows).
4. Run `python server.py` and open `http://127.0.0.1:8787`.
5. Choose a workspace password (12+ characters). Passwords are never in the repository, so this is always new.

## 2. Enter your access codes (Settings page)

| Setting | What it is | Where it comes from |
|---|---|---|
| Phone Number ID | Numeric id of the sending number | The provider's developer dashboard |
| Business Account ID | Numeric id of the account that owns your templates | Same dashboard |
| Access token | Long-lived token of a system user with messaging and management permissions (add catalogue permission if you use the catalogue) | Same dashboard |
| App secret | Used to check that incoming webhook calls are genuine | The app's settings page |
| Verify token | Any text you choose; the provider sends it back when you register the webhook | You choose it; the same text goes in both places |
| API version | For example `v25.0` | Shown in the dashboard |
| App ID | Optional, found automatically from the token when needed | Dashboard |
| Public web address | The https address people reach this computer on, only for counted links | Your tunnel or domain |
| Web-analytics property id and key file | Optional, for real link-visit numbers | Your analytics account (a service-account key `.json`) |

Press **Verify connection** after saving. It checks the number and template access without sending a message.

Each additional sending number is added with **Add a number** (name, phone number id, business account id) and shares the token and secrets of the first one.

## 3. Point the outside world at the new computer

This is the step people forget. The provider sends delivery updates and customer replies to a **callback address**, and that address leads to the *old* computer until you change it.

1. Start your tunnel or public address so that `https://YOUR-HOST/webhook` reaches `http://127.0.0.1:8787/webhook` on the new machine. Expose only `/webhook`.
2. In the provider's dashboard, set the callback URL to that address and the verify token to the one saved in Settings, and subscribe to the `messages` field.
3. Enter the same public address in Settings, "Public web address", if you use counted links.

Until this is done, sending still works but delivery status, replies and automatic opt-outs will not arrive.

## 4. Bring your data (optional)

Stop the server on the old computer, then copy the whole `data/` folder to the new one (same place next to `server.py`, or wherever `VERDANT_DATA` points). It contains:

- `verdant.db`: the main sender (contacts, lists, campaigns, conversations, settings including the credentials above)
- `sender-<name>.db`: one file per extra sending number
- `media/`: uploaded images, videos and documents used in templates

Because the access codes are inside those database files, copying `data/` also brings them with you, and you only need to redo section 3 (the callback address). Treat the folder like a password: it is unencrypted.

Do **not** run the old and the new computer at the same time against the same number: both would try to send the queue.

## 5. If you lose the password

Stop the server, open the database with any SQLite tool and delete only the `password` and `salt` rows from the `settings` table, then start again and choose a new password. Contacts and campaigns are untouched.

## What is not in the repository on purpose

Contacts, conversations, campaign history, every access code and password, and any uploaded media. Those live only in `data/`, which `.gitignore` excludes.
