"""Discord layer: slash commands, roles, reminders and the background loop."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands, tasks

from .config import Settings
from .logic import LogEntry, parse_duration
from .storage import JsonStore

log = logging.getLogger(__name__)

EMPTY_QUEUE_PING_EVERY = 20 * 60  # seconds between "queue is empty" pings


def _ts(seconds: float, style: str = "R") -> str:
    """Discord timestamp markup, rendered in each viewer's own time zone."""
    return f"<t:{int(seconds)}:{style}>"


class TurnQueue(commands.Cog):
    """Members queue up for a timed turn; the bot keeps order and pings the next person."""

    def __init__(self, bot: commands.Bot, settings: Settings, store: JsonStore) -> None:
        self.bot = bot
        self.settings = settings
        self.store = store
        self.state = store.load()
        self.lock = asyncio.Lock()
        self.status_message: discord.Message | None = None
        self.last_empty_ping = 0.0

    # --- helpers -------------------------------------------------------------
    @property
    def guild(self) -> discord.Guild | None:
        return self.bot.get_guild(self.settings.guild_id)

    @property
    def channel(self) -> discord.TextChannel | None:
        channel = self.bot.get_channel(self.settings.announce_channel_id)
        return channel if isinstance(channel, discord.TextChannel) else None

    def _role(self, role_id: int | None) -> discord.Role | None:
        guild = self.guild
        return guild.get_role(role_id) if guild and role_id else None

    def is_manager(self, member: discord.Member) -> bool:
        if member.guild_permissions.manage_guild:
            return True
        role_id = self.settings.manager_role_id
        return role_id is not None and any(r.id == role_id for r in member.roles)

    def _name(self, user_id: int) -> str:
        guild = self.guild
        member = guild.get_member(user_id) if guild else None
        return member.display_name if member else f"User {user_id}"

    async def _save_and_sync_role(self) -> None:
        """Persist state and move the 'next up' role to whoever is first in line."""
        self.store.save(self.state)
        role, guild = self._role(self.settings.next_role_id), self.guild
        if role is None or guild is None:
            return
        wanted = self.state.next_up
        try:
            for member in role.members:
                if member.id != wanted:
                    await member.remove_roles(role, reason="No longer next in the queue")
            if wanted is not None:
                member = guild.get_member(wanted)
                if member and role not in member.roles:
                    await member.add_roles(role, reason="Next in the queue")
        except discord.HTTPException as e:
            log.warning("Could not update the next-up role: %s", e)

    async def _announce(self, content: str, **kwargs) -> None:
        if self.channel:
            try:
                await self.channel.send(content, **kwargs)
            except discord.HTTPException as e:
                log.warning("Could not post to the announce channel: %s", e)

    def queue_embed(self) -> discord.Embed:
        embed = discord.Embed(title="Queue", color=0x2B9EB3)
        now = time.time()
        if self.state.turn_active(now):
            t = self.state.turn
            embed.description = f"**Current turn:** <@{t.user_id}>, ends {_ts(t.ends_at)}"
        else:
            embed.description = "Nobody is taking a turn right now."
        lines = [f"`{i}.` <@{uid}>" for i, uid in enumerate(self.state.queue, start=1)]
        embed.add_field(name="Waiting", value="\n".join(lines[:25]) or "Nobody yet. Use /join.", inline=False)
        return embed

    # --- member commands ---------------------------------------------------------
    @app_commands.command(description="Join the queue")
    async def join(self, interaction: discord.Interaction) -> None:
        async with self.lock:
            added = self.state.join(interaction.user.id)
            if added:
                await self._save_and_sync_role()
            pos = self.state.position(interaction.user.id)
        if added:
            await interaction.response.send_message(f"You're in the queue at position **{pos}**.")
        else:
            await interaction.response.send_message("You're already in the queue or on your turn.", ephemeral=True)

    @app_commands.command(description="Leave the queue")
    async def leave(self, interaction: discord.Interaction) -> None:
        async with self.lock:
            removed = self.state.leave(interaction.user.id)
            if removed:
                await self._save_and_sync_role()
        msg = "You left the queue." if removed else "You weren't in the queue."
        await interaction.response.send_message(msg, ephemeral=True)

    @app_commands.command(name="queue", description="Show the current turn and who is waiting")
    async def show_queue(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(embed=self.queue_embed(), ephemeral=True)

    @app_commands.command(description="Start your turn (you must be first in line, or the queue must be empty)")
    async def start(self, interaction: discord.Interaction) -> None:
        user, now = interaction.user, time.time()
        async with self.lock:
            if self.state.turn_active(now):
                await interaction.response.send_message(
                    f"<@{self.state.turn.user_id}> is on their turn until {_ts(self.state.turn.ends_at, 't')}.",
                    ephemeral=True,
                )
                return
            first = self.state.next_up
            if first is not None and first != user.id:
                await interaction.response.send_message(f"It's <@{first}>'s turn first.", ephemeral=True)
                return
            turn = self.state.start_turn(user.id, user.display_name, now, self.settings.turn_minutes * 60)
            await self._save_and_sync_role()
        await interaction.response.send_message(f"{user.mention} started their turn. It ends {_ts(turn.ends_at)}.")

    @app_commands.command(description="End your turn early")
    async def done(self, interaction: discord.Interaction) -> None:
        async with self.lock:
            turn = self.state.turn
            if turn is None or turn.user_id != interaction.user.id:
                await interaction.response.send_message("You don't have an active turn.", ephemeral=True)
                return
            self.state.end_turn()
            await self._save_and_sync_role()
        await interaction.response.send_message("Turn ended. Thanks!")
        await self._handover()

    @app_commands.command(description="Show who has taken the most turns")
    async def leaderboard(self, interaction: discord.Interaction) -> None:
        rows = self.state.top(10)
        if not rows:
            await interaction.response.send_message("No turns recorded yet.", ephemeral=True)
            return
        embed = discord.Embed(title="Leaderboard", color=0xE3A21A)
        embed.description = "\n".join(f"`{i}.` **{name}** {count}" for i, (name, count) in enumerate(rows, 1))
        await interaction.response.send_message(embed=embed)

    # --- manager commands ---------------------------------------------------
    manage = app_commands.Group(name="manage", description="Queue management (managers only)")

    async def _check_manager(self, interaction: discord.Interaction) -> bool:
        if isinstance(interaction.user, discord.Member) and self.is_manager(interaction.user):
            return True
        await interaction.response.send_message("Only queue managers can do that.", ephemeral=True)
        return False

    @manage.command(name="remove", description="Remove someone from the queue")
    async def manage_remove(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if not await self._check_manager(interaction):
            return
        async with self.lock:
            removed = self.state.leave(member.id)
            if removed:
                await self._save_and_sync_role()
        msg = f"Removed {member.display_name}." if removed else f"{member.display_name} isn't in the queue."
        await interaction.response.send_message(msg, ephemeral=True)

    @manage.command(name="reset", description="Empty the queue")
    async def manage_reset(self, interaction: discord.Interaction) -> None:
        if not await self._check_manager(interaction):
            return
        async with self.lock:
            self.state.reset_queue()
            await self._save_and_sync_role()
        await interaction.response.send_message("The queue is now empty.")

    @manage.command(name="settime", description="Change how long the current turn has left, e.g. 45m or 1h30m")
    async def manage_settime(self, interaction: discord.Interaction, duration: str) -> None:
        if not await self._check_manager(interaction):
            return
        seconds = parse_duration(duration)
        if seconds <= 0:
            await interaction.response.send_message("Use a duration like `45m` or `1h30m`.", ephemeral=True)
            return
        async with self.lock:
            if not self.state.turn_active(time.time()):
                await interaction.response.send_message("There is no active turn.", ephemeral=True)
                return
            self.state.set_remaining(seconds, time.time())
            self.store.save(self.state)
            ends = self.state.turn.ends_at
        await interaction.response.send_message(f"The current turn now ends {_ts(ends)}.")

    @manage.command(name="start", description="Start a turn for someone, e.g. if they can't use the bot")
    async def manage_start(
        self, interaction: discord.Interaction, member: discord.Member, duration: str | None = None
    ) -> None:
        if not await self._check_manager(interaction):
            return
        seconds = parse_duration(duration) if duration else self.settings.turn_minutes * 60
        if seconds <= 0:
            await interaction.response.send_message("Use a duration like `45m` or `1h30m`.", ephemeral=True)
            return
        async with self.lock:
            turn = self.state.start_turn(member.id, member.display_name, time.time(), seconds)
            await self._save_and_sync_role()
        await interaction.response.send_message(f"Started a turn for {member.mention}. It ends {_ts(turn.ends_at)}.")

    # --- background loop -----------------------------------------------------
    async def _handover(self) -> None:
        """Called when a turn ends: ping the next person, or the notify role if nobody is waiting."""
        nxt = self.state.next_up
        if nxt is not None:
            await self._announce(f"<@{nxt}> you're up! Use `/start` to begin your turn.")
            return
        role = self._role(self.settings.notify_role_id)
        now = time.time()
        if role and now - self.last_empty_ping >= EMPTY_QUEUE_PING_EVERY:
            self.last_empty_ping = now
            await self._announce(
                f"{role.mention} the queue is empty. Use `/join` to take the next turn.",
                allowed_mentions=discord.AllowedMentions(roles=[role]),
            )

    async def _post_daily_summary(self, turns: list[LogEntry]) -> None:
        if not turns:
            return
        tz = self.settings.timezone
        lines = [f"{datetime.fromtimestamp(t.started_at, tz):%H:%M} {t.name}" for t in turns]
        embed = discord.Embed(title="Yesterday's turns", description="\n".join(lines[:50]), color=0x2B9EB3)
        await self._announce("", embed=embed)

    @tasks.loop(minutes=1)
    async def tick(self) -> None:
        now = time.time()
        handover = remind = None
        async with self.lock:
            yesterday = self.state.roll_day(datetime.now(self.settings.timezone).date())
            if self.state.turn and not self.state.turn_active(now):
                handover = self.state.end_turn()
            elif self.state.needs_reminder(now, self.settings.remind_before_minutes * 60):
                self.state.turn.reminded = True
                remind = (self.state.next_up, self.state.turn.ends_at)
            self.store.save(self.state)
        if yesterday:
            await self._post_daily_summary(yesterday)
        if remind:
            user_id, ends_at = remind
            await self._announce(f"<@{user_id}> you're next. The current turn ends {_ts(ends_at)}.")
        if handover:
            await self._announce(f"{handover.name}'s turn has ended.")
            await self._handover()

    @tick.before_loop
    async def _wait_until_ready(self) -> None:
        await self.bot.wait_until_ready()

    async def cog_load(self) -> None:
        self.tick.start()

    async def cog_unload(self) -> None:
        self.tick.cancel()


class TurnQueueBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        intents.members = True  # needed to move the "next up" role between members
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.settings = settings

    async def setup_hook(self) -> None:
        await self.add_cog(TurnQueue(self, self.settings, JsonStore(self.settings.data_file)))
        guild = discord.Object(id=self.settings.guild_id)
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)  # guild sync is instant, global can take an hour
        log.info("Synced %d commands to guild %s", len(synced), self.settings.guild_id)

    async def on_ready(self) -> None:
        log.info("Logged in as %s", self.user)
