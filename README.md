# Turn Queue Bot

A Discord bot for communities that share something in timed turns: a game server slot, a practice room, a streaming slot or anything else where only one person goes at a time. Members join a queue with a slash command, the bot keeps the order, counts down the current turn, reminds whoever is next and keeps a leaderboard.

![CI](https://github.com/FabsG-ui/turn-queue-bot/actions/workflows/ci.yml/badge.svg)

## Features

- **Queue with slash commands:** `/join`, `/leave`, `/queue`.
- **Timed turns:** `/start` begins your turn (only if you're first in line), `/done` ends it early. When time runs out the bot hands over to the next person automatically.
- **Reminders:** the next person is pinged a configurable number of minutes before the current turn ends.
- **"Next up" role:** optionally moves a role to whoever is first in line, so they can see it in the member list.
- **Leaderboard and daily summary:** `/leaderboard` shows who has taken the most turns, and just after midnight the bot posts the day's turns.
- **Manager tools:** `/manage remove`, `/manage reset`, `/manage settime 45m`, `/manage start @member`. Members with *Manage Server* or a configured manager role can use them.
- **Survives restarts:** state is saved to a JSON file with atomic writes. A corrupt file is set aside instead of crashing the bot.

## Setup

1. Create an application and bot at the [Discord Developer Portal](https://discord.com/developers/applications). Under *Bot*, turn on the **Server Members Intent**.
2. Invite it with the `bot` and `applications.commands` scopes and the *Manage Roles*, *Send Messages* and *Embed Links* permissions. If you use the "next up" role, the bot's own role must sit above it.
3. Install and configure:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then fill in your token and IDs
python -m turnqueue
```

Requires Python 3.11 or newer.

## Configuration

| Variable | Required | Default | What it does |
|---|---|---|---|
| `DISCORD_TOKEN` | yes | | Bot token. Keep it in `.env`, never in code. |
| `GUILD_ID` | yes | | Server the commands are registered in. |
| `ANNOUNCE_CHANNEL_ID` | yes | | Where hand-overs, reminders and summaries are posted. |
| `NEXT_ROLE_ID` | no | | Role given to whoever is first in line. |
| `NOTIFY_ROLE_ID` | no | | Role pinged when a turn ends and nobody is waiting (at most every 20 minutes). |
| `MANAGER_ROLE_ID` | no | | Role allowed to use `/manage`. |
| `TURN_MINUTES` | no | 60 | Length of a turn. |
| `REMIND_BEFORE_MINUTES` | no | 10 | How early the next person is reminded. |
| `TIMEZONE` | no | Europe/Stockholm | Used for the daily summary. |
| `DATA_FILE` | no | data/state.json | Where state is stored. |

## How it's built

```
turnqueue/
  logic.py     queue, turns, leaderboard and day roll-over as plain Python (no Discord)
  storage.py   JSON persistence with atomic writes
  config.py    validated settings from environment variables
  bot.py       discord.py cog: slash commands, role sync, the once-a-minute background loop
tests/         pytest suite for the logic, storage, config and command handlers
```

Keeping the rules in `logic.py`, separate from Discord, makes them easy to test: the command handlers are tested with fake Discord objects, so the suite runs offline in under a second. An `asyncio.Lock` serialises state changes, so two people pressing `/start` at the same moment can't both get the turn.

## Development

```bash
pip install -r requirements-dev.txt
ruff check . && pytest
```

CI runs the same checks on every push.

## License

MIT
