"""Exercise the slash command handlers with fake Discord objects (no network)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from turnqueue.bot import TurnQueue, TurnQueueBot
from turnqueue.config import Settings
from turnqueue.storage import JsonStore


@pytest.fixture
def cog(tmp_path):
    settings = Settings.from_env(
        {"DISCORD_TOKEN": "x", "GUILD_ID": "1", "ANNOUNCE_CHANNEL_ID": "2", "DATA_FILE": str(tmp_path / "s.json")}
    )
    bot = MagicMock()
    bot.get_guild.return_value = None
    bot.get_channel.return_value = None
    return TurnQueue(bot, settings, JsonStore(settings.data_file))


def interaction(user_id, name="User"):
    user = SimpleNamespace(id=user_id, display_name=name, mention=f"<@{user_id}>")
    return SimpleNamespace(user=user, response=SimpleNamespace(send_message=AsyncMock()))


def reply(inter):
    args, kwargs = inter.response.send_message.call_args
    return (args[0] if args else ""), kwargs


async def test_join_start_done_flow(cog):
    a, b = interaction(1, "Alex"), interaction(2, "Bea")
    await cog.join.callback(cog, a)
    await cog.join.callback(cog, b)
    assert "position **2**" in reply(b)[0]

    wrong = interaction(2, "Bea")
    await cog.start.callback(cog, wrong)
    assert "turn first" in reply(wrong)[0]

    start = interaction(1, "Alex")
    await cog.start.callback(cog, start)
    assert "started their turn" in reply(start)[0]
    assert cog.state.queue == [2]

    busy = interaction(2, "Bea")
    await cog.start.callback(cog, busy)
    assert "on their turn" in reply(busy)[0]

    done = interaction(1, "Alex")
    await cog.done.callback(cog, done)
    assert cog.state.turn is None
    assert cog.store.load().queue == [2]  # state was saved


async def test_leave_and_duplicate_join(cog):
    a = interaction(1)
    await cog.join.callback(cog, a)
    again = interaction(1)
    await cog.join.callback(cog, again)
    assert reply(again)[1].get("ephemeral")
    out = interaction(1)
    await cog.leave.callback(cog, out)
    assert cog.state.queue == []


async def test_manage_commands_need_permission(cog):
    member = MagicMock(spec=discord.Member)
    member.id = 5
    member.guild_permissions.manage_guild = False
    member.roles = []
    cog.state.join(1)
    inter = interaction(5)
    inter.user = member
    await cog.manage_reset.callback(cog, inter)
    assert "Only queue managers" in reply(inter)[0]
    assert cog.state.queue == [1]

    member.guild_permissions.manage_guild = True
    ok = interaction(5)
    ok.user = member
    await cog.manage_reset.callback(cog, ok)
    assert cog.state.queue == []


async def test_tick_hands_over_when_turn_expires(cog):
    cog.state.join(2)
    cog.state.start_turn(1, "Alex", now=0, seconds=1)
    cog._announce = AsyncMock()
    await cog.tick.coro(cog)
    assert cog.state.turn is None
    sent = " ".join(c.args[0] for c in cog._announce.call_args_list)
    assert "Alex's turn has ended" in sent and "<@2> you're up" in sent


def test_bot_registers_commands(tmp_path):
    settings = Settings.from_env(
        {"DISCORD_TOKEN": "x", "GUILD_ID": "1", "ANNOUNCE_CHANNEL_ID": "2", "DATA_FILE": str(tmp_path / "s.json")}
    )
    bot = TurnQueueBot(settings)
    cog = TurnQueue(bot, settings, JsonStore(settings.data_file))
    names = {c.name for c in cog.get_app_commands()}
    assert names == {"join", "leave", "queue", "start", "done", "leaderboard", "manage"}
