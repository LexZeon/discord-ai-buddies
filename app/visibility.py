"""Opt-in visibility. Without the visible role, a member does not exist for the six bots.

Two self-assigned Discord roles decide it. Discord holds the answer and this PC only
stores the two role IDs. Neither role, both roles, a missing role or a failed lookup
all mean invisible.

Members choose in the roles channel. A deployment without one has no place to choose,
so there the switch is off and every member can be seen.
"""
import asyncio
from collections import deque
import json
import time

import aiohttp
import discord

import settings
import welcome

# Keys in visibility-roles.json. They stay the same when the names members see change.
VISIBLE = "Visible to AI Bots"
HIDDEN = "Invisible to AI Bots"
TITLES = {VISIBLE: "Visible to AI Buddies", HIDDEN: "Invisible to AI Buddies"}
COLORS = {VISIBLE: 0x57F287, HIDDEN: 0x4E5058}
REASON = "Member chose whether the AI Buddies can see them"
KEEP = 1920  # Seconds. Longer than the half-hour window for nearby chat.
RECHECK = 60  # Seconds. A busy channel must not ask Discord about the same person every time.
ON_ID, OFF_ID = "ai-buddies:sight-on:v1", "ai-buddies:sight-off:v1"
ASK = (
    "🙈 **The AI Buddies can’t see you.** They skipped your message, and nothing was sent to DeepSeek.\n"
    "Want to chat with them? If you say yes, DeepSeek processes your chats with them, and your "
    "recent public posts can give them context.\n"
    "I’ll only ask this once. You can change it anytime with **Edit my roles** in #roles."
)


class Ask(discord.ui.View):
    """Two buttons that keep working after a restart. Each click only changes the clicker."""

    def __init__(self, pick):
        super().__init__(timeout=None)
        self._pick = pick

    @discord.ui.button(label="Let them see me", emoji="👀", style=discord.ButtonStyle.primary, custom_id=ON_ID)
    async def on(self, interaction, button):
        await self._choose(interaction, True)

    @discord.ui.button(label="Stay invisible", emoji="🙈", style=discord.ButtonStyle.secondary, custom_id=OFF_ID)
    async def off(self, interaction, button):
        await self._choose(interaction, False)

    async def _choose(self, interaction, visible):
        uid = interaction.user.id
        if interaction.guild_id is None:
            await interaction.response.defer()
            done, text = await self._pick(uid, visible, interaction.id)
            if done:
                await interaction.edit_original_response(content=text, view=None)
            else:
                await interaction.followup.send(text)
            return
        if f"<@{uid}>" not in (interaction.message.content or ""):
            await interaction.response.send_message(
                "This question is for someone else. Use **Edit my roles** in #roles for yours.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        done, text = await self._pick(uid, visible, interaction.id)
        await interaction.edit_original_response(content=text)
        if done:
            try:
                await interaction.message.delete()
            except discord.DiscordException:
                pass  # It also deletes itself.


def enabled():
    return bool(settings.ROLES_CHANNEL_ID)


def _asked_file():
    return settings.HOME / "visibility-asked.json"


def _seen_file():
    return settings.HOME / "visibility-seen.json"


def _registry():
    # Separate from the badge registry, so an older version can still read that one.
    return settings.HOME / "visibility-roles.json"


def _read():
    try:
        data = json.loads(_registry().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if (not isinstance(data, dict) or data.get("guild") != settings.GUILD_ID
            or data.get("bot") != settings.APP_IDS[0]):
        raise ValueError("Wrong guild or bot")
    ids = data.get("roles")
    if (not isinstance(ids, dict) or not ids.keys() <= COLORS.keys()
            or any(type(rid) is not int or rid <= 0 for rid in ids.values())
            or len(set(ids.values())) != len(ids)):
        raise ValueError("Invalid visibility roles")
    return ids


def _write(ids):
    data = {"guild": settings.GUILD_ID, "bot": settings.APP_IDS[0], "roles": ids}
    settings.replace(_registry(), json.dumps(data))


class Sight:
    """Shared by all six clients. on_hide(user, stamp) clears a member's live conversation."""

    def __init__(self, on_hide):
        self._on_hide = on_hide
        self._setup = asyncio.Lock()
        self._changes = asyncio.Lock()
        self._seen = {}      # Message IDs posted by visible members. Never any text.
        self._checked = {}   # Members Discord just confirmed as visible, with an expiry.
        self._known = set()  # Members admitted since they last became visible.
        self._gone = set()   # Members who turned visibility off while the app was running.
        try:
            self._ids = _read()
        except (OSError, ValueError):
            self._ids = {}
        self._since = discord.utils.time_snowflake(discord.utils.utcnow())
        self._restore()
        self._offers = deque()
        try:
            self._asked = set(map(int, json.loads(_asked_file().read_text(encoding="utf-8"))))
        except FileNotFoundError:
            self._asked = set()
        except (OSError, ValueError, TypeError):
            self._asked = None  # Without a reliable list nobody can be asked twice, so ask nobody.

    # ---- who can be seen ----

    def sees(self, member):
        if not enabled():
            return True
        held = {role.id for role in getattr(member, "roles", ())}
        return self._ids.get(VISIBLE) in held and self._ids.get(HIDDEN) not in held

    def admit(self, message):
        """Discord sends the author's current roles with every server message."""
        if not self.member(message.author, message.id):
            return False
        self._seen[message.id] = time.monotonic() + KEEP
        return True

    def admitted(self, mid):
        """Whether a visible member wrote this recent post."""
        return not enabled() or mid in self._seen

    def member(self, member, stamp):
        if self.sees(member):
            self._known.add(member.id)
            self._gone.discard(member.id)
            return True
        # A moderator can also change these roles. The next message reveals that.
        if member.id in self._known:
            self._leave(member.id, stamp)
        return False

    def gone(self, uid):
        return uid in self._gone

    def _leave(self, uid, stamp):
        self._gone.add(uid)
        self._checked.pop(uid, None)  # The member's own switch works at once.
        if uid in self._known:
            self._known.discard(uid)
            self._on_hide(uid, stamp)

    async def now(self, guild, uid):
        """Ask Discord. Members are not cached, and any doubt means invisible."""
        if not enabled():
            return True
        try:
            member = await asyncio.wait_for(guild.fetch_member(uid), timeout=2)
        except (discord.DiscordException, aiohttp.ClientError, OSError, asyncio.TimeoutError):
            return False
        return bool(member and member.id == uid and self.sees(member))

    async def only(self, messages, current):
        """Keep bots' posts and posts by people who were visible then and still are.

        Also return the IDs of the other members' posts that were left out. They only mark a
        gap in the conversation. The author, text and time never leave this function.
        """
        if not enabled():
            return messages, frozenset()
        def joined(m):
            return getattr(m, "type", None) == discord.MessageType.new_member
        kept = [m for m in messages if m.author.bot or m.id in self._seen or joined(m)]
        # The current author was checked when this message arrived.
        moment = time.monotonic()
        people = {m.author.id for m in kept if not m.author.bot}
        fresh = {uid for uid in people if self._checked.get(uid, 0) > moment}
        others = list(people - fresh - self._gone - {current.author.id})
        answers = await asyncio.gather(*(self.now(current.guild, uid) for uid in others))
        confirmed = {uid for uid, visible in zip(others, answers) if visible}
        self._checked.update(dict.fromkeys(confirmed, moment + RECHECK))
        # Someone may have turned visibility off while Discord was answering.
        allowed = (fresh | confirmed | {current.author.id}) - self._gone
        kept = [m for m in kept if m.author.bot or m.author.id in allowed]
        shown = {m.id for m in kept}
        # Nobody knows who was visible for an unlisted post from before this start. Leave no marker.
        return kept, frozenset(m.id for m in messages if m.id not in shown and not m.author.bot
                               and not joined(m) and m.author.id != current.author.id
                               and (m.id in self._seen or m.id >= self._since))

    def purge(self):
        now = time.monotonic()
        self._seen = {mid: expiry for mid, expiry in self._seen.items() if expiry > now}
        self._checked = {uid: expiry for uid, expiry in self._checked.items() if expiry > now}

    def save(self):
        """Keep the IDs of recent visible posts over a restart. Never any text, name or channel."""
        self.purge()
        shift = time.time() - time.monotonic()
        rows = {str(mid): expiry + shift for mid, expiry in self._seen.items()}
        settings.replace(_seen_file(), json.dumps(rows))

    def _restore(self):
        try:
            rows = json.loads(_seen_file().read_text(encoding="utf-8"))
            now, shift = time.time(), time.time() - time.monotonic()
            self._seen = {int(mid): expiry - shift for mid, expiry in rows.items() if now < expiry <= now + KEEP}
        except (OSError, ValueError, TypeError, AttributeError):
            self._seen = {}  # An unlisted post is left out, so this only shortens the context.

    # ---- one question, once ----

    def _save_asked(self):
        settings.replace(_asked_file(), json.dumps(sorted(self._asked)))

    async def offer(self, message, member, pick, *, public_reply):
        """Ask an undecided member who called a bot, once ever. Runs locally, without DeepSeek."""
        uid = member.id
        held = {role.id for role in getattr(member, "roles", ())}
        # Both roles at once is not an answer. Discord's own join questions could cause it.
        declined = self._ids.get(HIDDEN) in held and self._ids.get(VISIBLE) not in held
        now = time.monotonic()
        while self._offers and self._offers[0] <= now - 60:
            self._offers.popleft()
        if (self._asked is None or uid in self._asked or len(self._offers) >= 5 or declined):
            return False
        # Record it before sending. A lost response may still have been delivered.
        self._asked.add(uid)
        self._offers.append(now)
        try:
            self._save_asked()
        except OSError:
            self._asked.discard(uid)
            return False
        quiet = discord.AllowedMentions.none()
        try:
            await message.author.send(ASK, view=Ask(pick), allowed_mentions=quiet)
            return True
        except discord.Forbidden:
            pass  # Private messages are closed.
        except (discord.DiscordException, aiohttp.ClientError, OSError, asyncio.TimeoutError):
            return True
        if public_reply:
            try:
                await message.reply(f"<@{uid}> {ASK}", view=Ask(pick), mention_author=False,
                                    allowed_mentions=quiet, delete_after=60)
                return True
            except discord.Forbidden:
                pass
            except (discord.DiscordException, aiohttp.ClientError, OSError, asyncio.TimeoutError):
                return True
        # Nothing could be shown, so this member has not been asked yet.
        self._asked.discard(uid)
        try:
            self._save_asked()
        except OSError:
            pass
        return False

    # ---- the two roles ----

    def _usable(self, roles, channels):
        """By ID, so an organizer may rename them. Same safety checks as the badges."""
        keys = {rid: key for key, rid in self._ids.items()}
        safe = welcome._safe({r.name: r.id for r in roles if r.id in keys}, roles, channels)
        return {keys[r.id]: r for r in safe.values()}

    def role_ids(self):
        return frozenset(self._ids.values())

    def ready(self, guild):
        return welcome._can_manage(guild) and self._usable(guild.roles, guild.channels).keys() == COLORS.keys()

    async def prepare(self, guild, *, repair=False):
        """Create each role once. Only the owner's repair replaces a deleted one."""
        if not welcome._can_manage(guild):
            return False
        async with self._setup:
            try:
                ids = _read()
                roles = list(await guild.fetch_roles())
                existing = {r.id for r in roles}
                names = {r.name.casefold() for r in roles}
                for name, color in COLORS.items():
                    if name in ids and (ids[name] in existing or not repair):
                        continue
                    if TITLES[name].casefold() in names:
                        continue  # Never adopt someone else's role by its name.
                    role = await guild.create_role(
                        name=TITLES[name], colour=discord.Colour(color), permissions=discord.Permissions.none(),
                        hoist=False, mentionable=False, reason="Opt-in visibility for the AI Buddies")
                    roles.append(role)
                    ids[name] = role.id
                    _write(ids)
                self._ids = ids
                return self._usable(roles, await guild.fetch_channels()).keys() == COLORS.keys()
            except (OSError, ValueError, discord.DiscordException):
                return False

    async def choose(self, guild, uid, visible, stamp):
        """Return (done, text). Take the old role away first, so a half-finished change is invisible."""
        sorry = False, "I couldn’t change who can see you. Please try again in **#roles**."
        if not visible:
            self._leave(uid, stamp)  # Stop at once, even before Discord confirms.
        if not welcome._can_manage(guild):
            return sorry
        async with self._changes:
            try:
                member = await guild.fetch_member(uid)
                if member.id != uid or member.bot or member.guild.id != settings.GUILD_ID:
                    return sorry
                roles, channels = await asyncio.gather(guild.fetch_roles(), guild.fetch_channels())
                usable = self._usable(roles, channels)
                if usable.keys() != COLORS.keys():
                    return False, "The visibility roles need an organizer’s attention. Nothing changed."
                add, drop = (usable[VISIBLE], usable[HIDDEN]) if visible else (usable[HIDDEN], usable[VISIBLE])
                held = {r.id for r in member.roles}
                if drop.id in held:
                    await member.remove_roles(drop, atomic=True, reason=REASON)
                if add.id not in held:
                    await member.add_roles(add, atomic=True, reason=REASON)
            except (discord.DiscordException, OSError, asyncio.TimeoutError):
                return sorry
        return True, ("👀 The AI Buddies can see your new messages now. Say one of their names, @mention them "
                      "or send a DM." if visible else "🙈 You’re invisible to all six AI Buddies.")
