"""Koko's optional morning brief. One delivery attempt per Pacific date."""

import asyncio
from contextlib import closing
import logging
import sqlite3

import discord

import brain
import cast
import digest
import settings


_ON = {"开启早报", "morning on"}
_OFF = {"关闭早报", "morning off"}
COMMANDS = _ON | _OFF | {"早报状态", "morning status"}
_LOG = logging.getLogger(__name__)


def _state(change=None, claim=None):
    """Persist settings and reserve the day atomically, even across two app instances."""
    path = settings.HOME / "morning.sqlite3"
    if change is None and not path.exists():
        return None
    settings.HOME.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(path, timeout=0.5)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS delivery (
            guild INTEGER PRIMARY KEY, channel INTEGER, language TEXT, last_attempt TEXT)""")
        gid = settings.GUILD_ID
        if change is not None:
            db.execute("""INSERT INTO delivery (guild,channel,language) VALUES (?,?,?)
                ON CONFLICT(guild) DO UPDATE SET channel=excluded.channel,
                language=excluded.language""", (gid, *change))
        if claim is not None:
            day, channel, lang = claim
            return db.execute("""UPDATE delivery SET last_attempt=? WHERE guild=?
                AND channel=? AND language=? AND (last_attempt IS NULL OR last_attempt<?)""",
                (day, gid, channel, lang, day)).rowcount == 1
        return db.execute("SELECT channel,language,last_attempt FROM delivery WHERE guild=?",
                          (gid,)).fetchone()


def _text_channel(channel):
    return (isinstance(channel, discord.TextChannel)
            and channel.type == discord.ChannelType.text
            and channel.guild.id == settings.GUILD_ID)


def _can_publish(channel):
    """The owner can choose a news channel, but the badge board stays reserved."""
    if not _text_channel(channel) or channel.id == settings.ROLES_CHANNEL_ID:
        return False
    me = channel.guild.me
    if not me or me.id != settings.APP_IDS[0]:
        return False
    permissions = channel.permissions_for(me)
    return permissions.view_channel and permissions.send_messages


class Schedule:
    def __init__(self, client, brief):
        self.client, self.brief = client, brief

    async def command(self, message, command):
        zh = not command.startswith("morning ")
        bot_id = settings.APP_IDS[0]
        target = cast.addressed(message.content, bot_id, {u.id for u in message.mentions},
                                0, set(range(len(cast.NAMES))))
        if (command not in COMMANDS or not self.client.user or self.client.user.id != bot_id
                or not message.guild or message.guild.id != settings.GUILD_ID
                or message.author.bot or message.webhook_id is not None
                or message.author.id != message.guild.owner_id or not _text_channel(message.channel)
                or not target or target[0] or target[1].casefold().strip(" \t\r\n。！？!?.,，") != command):
            return "Only the server owner can manage the brief by addressing Koko in a text channel."
        try:
            if command in _OFF:
                _state(change=(None, None))
                return "Daily posts are off."
            if command in _ON:
                if not _can_publish(message.channel):
                    return "Choose a text channel where Koko can post. #roles is for badges only."
                _state(change=(message.channel.id, "zh" if zh else "en"))
                return f"{'Chinese' if zh else 'English'} briefs are on here. I’ll post at 8 AM Pacific when online."
            row = _state()
        except (OSError, sqlite3.Error):
            return "I couldn't access the schedule."
        if not row or not row[0]:
            return "Daily posts are off."
        channel, lang, _ = row
        return f"Daily {'Chinese' if lang=='zh' else 'English'} brief in <#{channel}> at 8 AM Pacific when online."

    def _ready(self):
        return (self.client.is_ready() and self.client.user
                and self.client.user.id == settings.APP_IDS[0])

    async def tick(self):
        now = brain.now()
        if now.hour != 8 or not self._ready():
            return
        day = now.date().isoformat()
        row = _state()
        if not row:
            return
        cid, lang, last = row
        if not cid or lang not in ("zh", "en") or (last and last >= day):
            return
        if not _can_publish(self.client.get_channel(cid)):
            return
        post = await self.brief(day, lang)
        # Generation may outlast the delivery window or race an owner disabling it.
        now = brain.now()
        if (not digest.has_sources(post) or now.date().isoformat() != day
                or now.hour != 8 or not self._ready()):
            return
        channel = self.client.get_channel(cid)
        if _can_publish(channel) and _state(claim=(day, cid, lang)):
            # A timeout may mean Discord received the post. Do not retry today.
            await channel.send(post, allowed_mentions=discord.AllowedMentions.none(),
                               suppress_embeds=True)

    async def run(self):
        while not self.client.is_closed():
            try:
                await self.tick()
            except Exception as exc:
                _LOG.warning("Morning brief unavailable (%s)", type(exc).__name__)
            await asyncio.sleep(30)
