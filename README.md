# Discord “Order Ops” Bot (Python + SQLite)

This is a **Discord bot** for managing “order jobs” inside a server: intake a link, collect notes, post a preview embed, track status, and attach receipts / text for record-keeping.

It does **not** automate third‑party checkout flows. It’s designed for **human-in-the-loop operations** and clear audit logs.

## Setup

### 1) Create a Discord bot

- Create an app + bot in the Discord Developer Portal.
- Enable **Privileged Gateway Intents** if you later add message-content features (this project doesn’t require them by default).
- Copy the bot token.

### 2) Configure env

Copy `.env.example` to `.env` and fill in values:

- **DISCORD_TOKEN**: your bot token
- **SQLITE_PATH**: path to sqlite DB file (default `bot.db`)
- **ADMIN_ROLE_IDS**: optional comma-separated role IDs that can run admin commands

### 3) Install + run

```bash
py -m venv .venv
.venv\Scripts\activate
py -m pip install -r requirements.txt
py bot.py
```

## Commands

All commands are **slash commands**.

### Order commands

- `/order create group_link notes`
- `/order list status`
- `/order show order_id`
- `/order set_status order_id status` (admin-gated if `ADMIN_ROLE_IDS` set)
- `/order add_receipt order_id attachment notes`
- `/order add_text order_id text` (paste receipt or cart text)

## Data

SQLite tables:

- `orders`: the job record (link, notes, status, timestamps)
- `order_artifacts`: attachments / pasted text tied to an order

## Troubleshooting

- If slash commands don’t appear, re-invite the bot with `applications.commands` scope.
- If you edit commands, restarting the bot may take a minute to propagate.

