"""One local, in-character greeting for a human joining the club."""
import asyncio
from asyncio import sleep
import random
import time

import aiohttp
import discord

import settings


# Keep the member reference inside the line. Discord renders their display name.
# No nickname, prompt, profile or roster is sent to the model.
LINES = (
    (  # Koko
        "Bloop!! Welcome, {who}!! I made you a bubble. Wait. It popped. 🐳🫧",
        "Ehehe, {who} is here!! I did a whole victory lap of the fishbowl 🐳",
        "Welcome aboard, {who}!! I brought confetti and now it’s all wet 🎉🐳",
        "Woooow!! Hi, {who}!! 🐳 I was waving so hard I made a little wave 🌊",
    ),
    (  # Rika
        "Welcome, {who}. I saved you a seat. It just… happened to be free. 🦦",
        "Oh, hey {who}. I put the good snacks aside for you. Don’t make a big deal of it. 🦦",
        "Welcome, {who}. Got a half-finished project? Fine, I’ll take a peek. 🛠️🦦",
        "Tch… {who}, you’re here! I only checked the door twice. Welcome. 🦦",
    ),
    (  # Mimi
        "wu… hi, {who}… I saved you the quiet seat by the window 🦉🌙",
        "eeeee… {who}’s here! *peeks over a book* h-hi, welcome in 🦉",
        "ennn… welcome, {who} 🌱 It’s okay to just lurk for a bit. I do too.",
        "wu… {who}, can I be the first to say hi? *tiny wing wave* 🦉",
    ),
    (  # Zeno
        "Welcome, {who}. Take your time. The cocoa’s still hot. ☕",
        "Hey, {who}. No intro speech required. Glad you’re here. ❄️",
        "Welcome, {who}. If your idea’s still a sketch, that’s a good place to start. ☕",
        "Mm. You made it, {who}. I kept the seat by the outlet free. 🔌",
    ),
    (  # Niko
        "And {who} sticks the landing!! The crowd goes wild! 🍌🎤",
        "Mic check, one two… WELCOME, {who}!! Sorry, that was the banana. 🍌🐶",
        "Whoa! {who} just joined! My tail has knocked over the welcome sign 🐶🎉",
        "Hi, {who}!! 🐶 One high five, coming right up. Wait, which paw?",
    ),
    (  # Yuki
        "Ohhh, {who}… pick a hand. 🐾 Hehe, there’s candy in both. Welcome! 🍬",
        "Welcome, {who} 🐈‍⬛ Bet I can make you smile before you finish reading th— 👀",
        "Psst, {who}. The secret entry test was finding the door. You passed. 🐾🩷",
        "Hehe, welcome in, {who} 🐾 Quick, act casual. The whale’s got confetti again.",
    ),
)


def _fresh(stamp):
    return stamp is None or (discord.utils.utcnow() - stamp).total_seconds() <= 300


def _inside(member, asks):
    """They can talk now: rules accepted, and Discord's own join questions answered if there are any."""
    flags = getattr(member, "flags", None)
    return (not getattr(member, "pending", False)
            and (not asks or bool(flags and flags.completed_onboarding)))


class Door:
    """One newcomer between joining and being greeted."""

    def __init__(self, alive):
        self.alive = alive
        self.knock = asyncio.Event()
        self.waiting, self.spoke, self.gone = True, False, False
        self.reference = None


class Greeter:
    """Shared by all six clients on the squad's single event loop."""

    PATIENCE = 86400  # Seconds. After that, only Discord's own join notice can start a greeting.
    PACE = 5  # Seconds between the first checks.

    def __init__(self, can_reply):
        self.clients = {}
        self.can_reply = can_reply
        self._joins = {}
        self._sent = {}
        self._doors = {}
        self.watching = False  # Koko receives join events.
        self._asks, self._asks_until, self._asking = False, 0, asyncio.Lock()

    def purge(self):
        now = time.monotonic()
        for cache in (self._joins, self._sent):
            for uid in [uid for uid, expiry in cache.items() if expiry <= now]:
                del cache[uid]

    def first_join(self, member):
        # A member event also starts Koko's private picker, independently of
        # whether a visible system message arrived first.
        now = time.monotonic()
        if (member.bot or member.guild.id != settings.GUILD_ID
                or not _fresh(getattr(member, "joined_at", None))
                or self._joins.get(member.id, 0) > now):
            return False
        self._joins[member.id] = now + 300
        return True

    async def _questions(self, guild):
        """Whether Discord asks newcomers something before they can talk. A failed check keeps the last answer."""
        async with self._asking:
            if time.monotonic() >= self._asks_until:
                self._asks_until = time.monotonic() + 5
                try:
                    found = await asyncio.wait_for(guild.onboarding(), timeout=5)
                    self._asks = bool(found.enabled and any(p.in_onboarding for p in found.prompts))
                    self._asks_until += 55
                except (discord.DiscordException, aiohttp.ClientError, OSError, asyncio.TimeoutError):
                    pass
            return self._asks

    def open(self, uid, alive):
        door = self._doors[uid] = Door(alive)
        return door

    def shut(self, uid, door):
        if self._doors.get(uid) is door:
            del self._doors[uid]

    def at_door(self, uid):
        door = self._doors.get(uid)
        return door is not None and door.alive()

    async def wait(self, door, member, since):
        """Return the member once they can talk, or None if they left or never finished.

        The member cache is off, so Discord's change events don't reach us and Koko has to ask.
        """
        while door.alive():
            door.knock.clear()
            if door.gone:
                return None
            if door.spoke or _inside(member, await self._questions(member.guild)):
                door.waiting = False
                return None if door.gone else member
            age = time.time() - since
            if age > self.PATIENCE:
                return None
            # Check less often as time passes, and share the pace when many people join at once.
            pause = min(300, max(self.PACE, age / 10)) * max(1, len(self._doors) / 5)
            try:
                await asyncio.wait_for(door.knock.wait(), pause)
            except asyncio.TimeoutError:
                pass
            if door.gone or not door.alive():
                return None
            try:
                member = await member.guild.fetch_member(member.id)
            except discord.NotFound:
                return None
            except (discord.DiscordException, aiohttp.ClientError, OSError, RuntimeError, asyncio.TimeoutError):
                pass  # RuntimeError: this connection just closed. The next one starts over.
        return None

    def spoke(self, uid):
        """Discord lets nobody post before the questions are done."""
        door = self._doors.get(uid)
        if door and door.waiting:
            door.spoke = True
            door.knock.set()

    def left(self, uid):
        door = self._doors.get(uid)
        if door:
            door.gone = True
            door.knock.set()
        if uid not in self._sent:
            self._joins.pop(uid, None)  # Someone who comes back still gets their welcome.

    async def notice(self, message):
        if (message.type != discord.MessageType.new_member
                or not message.guild or message.guild.id != settings.GUILD_ID
                or message.channel.id != settings.GENERAL_CHANNEL_ID
                or message.webhook_id is not None or message.author.bot
                or not _fresh(message.created_at)):
            return
        # A reply must be sent by the selected account, not the account that
        # happened to receive this copy of the gateway event.
        ref = discord.MessageReference(message_id=message.id, channel_id=message.channel.id,
                                       guild_id=message.guild.id, fail_if_not_exists=False)
        door = self._doors.get(message.author.id)
        if door and door.waiting:
            door.reference = ref
            door.knock.set()
            return
        if (not door and self.watching and 0 in self.clients
                and not _inside(message.author, await self._questions(message.guild))):
            return  # Koko's join event waits until they are inside.
        await self._send(message.author.id, ref)

    async def fallback(self, uid):
        # Prefer the public join notice. It may be disabled or arrive after
        # the member event. Never scan chat history for an old arrival.
        if not self.clients or self._sent.get(uid, 0) > time.monotonic():
            return
        await sleep(2)
        door = self._doors.get(uid)
        if not door or not door.gone:
            await self._send(uid, door.reference if door else None)

    def _candidates(self):
        for i, client in self.clients.items():
            if not client.is_ready() or not client.user or client.user.id != settings.APP_IDS[i]:
                continue
            channel = client.get_channel(settings.GENERAL_CHANNEL_ID)
            if (not isinstance(channel, discord.TextChannel)
                    or channel.id != settings.GENERAL_CHANNEL_ID
                    or channel.type != discord.ChannelType.text
                    or channel.guild.id != settings.GUILD_ID
                    or not self.can_reply(channel)):
                continue
            public = channel.permissions_for(channel.guild.default_role)
            if public.view_channel and public.send_messages:
                yield i, channel

    async def _send(self, uid, reference):
        now = time.monotonic()
        if (type(uid) is not int or uid <= 0 or uid in settings.APP_IDS
                or self._sent.get(uid, 0) > now):
            return
        choices = list(self._candidates())
        if not choices:
            return
        i, channel = random.choice(choices)
        text = random.choice(LINES[i]).format(who=f"<@{uid}>")
        # Claim before any I/O. A timeout can mean the post succeeded, so
        # never let another account retry that potentially delivered welcome.
        self._sent[uid] = now + 300
        await channel.send(text, reference=reference, mention_author=False,
                           allowed_mentions=discord.AllowedMentions.none(), suppress_embeds=True)
