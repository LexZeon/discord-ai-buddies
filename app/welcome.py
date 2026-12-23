"""Koko’s private onboarding form. Optional badges and separate profile consent."""
from __future__ import annotations

import asyncio
import json
import time

import aiohttp
import discord

import profiles
import settings


AFFILIATION = ("University Student", "University Staff")
# Never trust an existing role by its name. New deployments have no pre-approved IDs.
PROVISIONED = {}
INTERESTS = ("AI Research", "ML Engineering", "AI Creator", "Startups",
             "AI Safety", "AI Policy", "AI Explorer")
GOALS = ("Read Papers", "Find a Cofounder", "Build a Project", "Creative Collab", "Events")
STANCE = ("Pro-AI", "Neutral", "Undecided", "Against AI")
GROUPS = (AFFILIATION, INTERESTS, GOALS, STANCE)
SINGLE_CHOICE = {0, 3}
COLORS = dict(zip(AFFILIATION + INTERESTS + GOALS + STANCE, (
    0x3498DB, 0xF1C40F, 0x9B59B6, 0x1ABC9C, 0xE91E63, 0xE67E22, 0x2ECC71, 0x71368A,
    0x206694, 0x607D8B, 0xC27C0E, 0x11806A, 0xAD1457, 0xA84300,
    0x1F8B4C, 0x979C9F, 0x546E7A, 0xE74C3C,
), strict=True))
AGAIN = "Reopen the picker in **#roles** or DM me **Koko roles** anytime."
REASON = "Member requested optional club badges"
CHAT_GUIDE = (
    "**Chatting with the AI Buddies**\n"
    "They are AI chat bots. Say a Buddy’s name, @mention them or send a DM. In public chat you can also use **Reply** "
    "on a Buddy’s message, even with the ping off. After each reply in a channel, "
    "you can follow up for 3 minutes without calling their name again. Say **stop** to end the chat.\n\n"
    "In public chat, a Buddy can @ one other AI Buddy for a second take. Follow-ups go to the last "
    "Buddy that answered you. Private chats stay with the Buddy you messaged.\n\n"
    "DeepSeek processes chats and may check follow-ups. It can check a Buddy’s name anywhere in a "
    "public message to decide who should answer, if anyone. For short reactions in public chat, "
    "it may choose silence, one emoji or a short line. Public replies can use your display name, "
    "channel and up to 20 posts from the same public text channel in the last 30 minutes, including "
    "other members’ messages, display names, times and who replied to whom. Questions about arrivals "
    "can include a public join notice. Keep sensitive details out of chat.\n\n"
    "In public text channels with auto-replies enabled (except **#roles**), an unanswered message "
    "may be processed after one minute and one Buddy may tag you. Add **no reply** to skip "
    "plain-name checks and the automatic ping, and keep that message out of nearby context.\n\n"
    "**Personal memory is off by default.** DM any Buddy **profile** to view yours, **profile on** to "
    "opt in, **profile off** to pause or **profile delete** to erase it and turn it off."
)
CONSENT_QUESTION = (
    "## 📝 Profile\n"
    "**Can the AI Buddies remember little things about you?** Off by default.\n"
    "If you say yes, the six AI Buddies share one locally encrypted note (up to 1,000 UTF-8 bytes). "
    "It can include small things like a snack you tried or a project you finished. "
    "Whatever you tell a Buddy can update it, in public chat and in DMs. Only your own chats "
    "send your note to DeepSeek, and it can shape replies in public. This choice is private and gives you no badge.\n"
    "**No thanks** pauses an existing note. Pick neither to keep your setting. DM any Buddy **profile** to "
    "read your note or **profile delete** to erase it."
)
SIGHT_QUESTION = (
    "## 👀 Visibility\n"
    "**Can the AI Buddies see you?** Right now: {now}\n"
    "While they can’t, they skip your messages, never reply to you and send nothing you write to DeepSeek. "
    "Pick **AI Buddies can see me** to chat with them. You can switch back anytime. They stop at once and "
    "forget your recent chats."
)
SIGHT_GUIDE = (
    "**The AI Buddies can’t see you by default.** They skip your messages, never reply to you and send "
    "nothing you write to DeepSeek. To chat with them, open **Edit my roles** in **#roles**, pick "
    "**AI Buddies can see me**, then **Save**. Switch back anytime. They stop at once and forget your recent chats."
)
JOIN_GUIDE = (
    "**The AI Buddies see you only if you picked “AI Buddies can see me” when you joined.** Otherwise they skip your "
    "messages, never reply to you and send nothing you write to DeepSeek. Switch anytime with "
    "**Edit my roles** in **#roles**. Turning it off works at once, and they forget your recent chats."
)
AT_THE_DOOR = "**your answer when you joined**"
SEEN, UNSEEN = "👀 **AI Buddies can see me**", "🙈 **AI Buddies can’t see me**"
UNSAVED = "Nothing changes until you tap **Save**."
BLUE, YELLOW, PINK = 0x347FDA, 0xFEE75C, 0xEB459E


def _in_roles(interaction):
    return (interaction.guild_id == settings.GUILD_ID and bool(settings.ROLES_CHANNEL_ID)
            and interaction.channel_id == settings.ROLES_CHANNEL_ID)


def _registry():
    return settings.HOME / "onboarding-roles.json"


def _read():
    try:
        data = json.loads(_registry().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if (not isinstance(data, dict) or data.get("guild") != settings.GUILD_ID
            or data.get("bot") != settings.APP_IDS[0]):
        raise ValueError("Wrong guild or bot")
    ids = data.get("roles")
    if (not isinstance(ids, dict) or any(name not in COLORS or type(rid) is not int
            or rid <= 0 for name, rid in ids.items()) or len(set(ids.values())) != len(ids)):
        raise ValueError("Invalid badge IDs")
    return ids


def _write(ids):
    data = {"guild": settings.GUILD_ID, "bot": settings.APP_IDS[0], "roles": ids}
    settings.replace(_registry(), json.dumps(data))


def _can_manage(guild):
    return bool(settings.ROLES_CHANNEL_ID and guild and guild.id == settings.GUILD_ID and guild.me
                and guild.me.id == settings.APP_IDS[0] and guild.me.guild_permissions.manage_roles)


def _safe(ids, roles, channels):
    """Fail closed for changed role names, permissions, hierarchy or channel overrides."""
    overrides = {target.id for channel in channels for target in channel.overwrites}
    return {r.name: r for r in roles
            if ids.get(r.name) == r.id and r.id not in overrides and not r.permissions.value
            and not r.mentionable and not r.managed and not r.is_default() and r.is_assignable()}


class Onboarding:
    def __init__(self, client, *, profile_store=None, sight=None):
        self.client = client
        self.sight = sight
        self.profiles = profile_store if profile_store is not None else profiles.Store()
        self._setup = asyncio.Lock()
        self._changes = tuple(asyncio.Lock() for _ in range(32))
        self._active = {}

    def first_setup(self, guild):
        """Only bootstrap the approved guild once. Later repairs require the owner."""
        return _can_manage(guild) and not _registry().exists()

    def ready(self, guild):
        """Cached health check, never used as authorization to grant roles."""
        try:
            return bool(_can_manage(guild) and
                        _safe(_read(), guild.roles, guild.channels).keys() == COLORS.keys())
        except (ValueError, OSError):
            return False

    async def prepare(self, guild):
        """Initial provisioning or a guild-owner repair. Never adopt roles by name."""
        if not _can_manage(guild):
            return "Only Koko can set up badges here. Check Manage Roles."
        async with self._setup:
            try:
                ids = _read()
                roles = list(await guild.fetch_roles())
                existing = {r.id for r in roles}
                names = {r.name.casefold() for r in roles}
                known = {name: rid for name, rid in PROVISIONED.items()
                         if name in COLORS and name not in ids and rid in existing}
                if known:
                    verified = _safe(known, roles, await guild.fetch_channels())
                    if verified:
                        ids.update({name: role.id for name, role in verified.items()})
                        _write(ids)
                for name, color in COLORS.items():
                    if name in known or ids.get(name) in existing or name.casefold() in names:
                        continue
                    role = await guild.create_role(
                        name=name, colour=discord.Colour(color), permissions=discord.Permissions.none(),
                        hoist=False, mentionable=False, reason="AI Buddies optional profile badges")
                    roles.append(role)
                    ids[name] = role.id
                    _write(ids)
                safe = _safe(ids, roles, await guild.fetch_channels())
            except (OSError, ValueError, discord.DiscordException):
                return "Setup incomplete. Check Koko's role permissions and local badge registry."
            skipped = [n for n in COLORS if n not in safe]
            if skipped:
                return "Skipped conflicting or unsafe badges — " + ", ".join(skipped) + ". Existing roles were left alone."
            return f"All {len(safe)} optional badges are ready. {AGAIN}"

    async def send(self, member, *, joining=False):
        if member.bot or member.guild.id != settings.GUILD_ID:
            return False
        return bool(await self._deliver(member, member.send, private=False, joining=joining))

    async def _asked_by_discord(self, guild):
        """Whether Discord's own join question already asks about visibility. Any doubt means Koko asks."""
        roles = self.sight.role_ids() if self.sight else frozenset()
        if len(roles) != 2:
            return False
        try:
            found = await asyncio.wait_for(guild.onboarding(), timeout=5)
            return bool(found.enabled and any(
                prompt.in_onboarding and prompt.required
                and roles <= {rid for option in prompt.options for rid in option.role_ids}
                for prompt in found.prompts))
        except (discord.DiscordException, aiohttp.ClientError, OSError, asyncio.TimeoutError):
            return False

    async def open_private(self, interaction):
        """Use only after the #roles button has deferred an ephemeral response."""
        guild = self.client.get_guild(settings.GUILD_ID)
        user = interaction.user
        error = "Open the badge picker in **#roles** as a current server member."
        if (_in_roles(interaction) and user and not user.bot and type(user.id) is int
                and user.id > 0 and guild and guild.id == settings.GUILD_ID):
            if not self.ready(guild):
                error = "Badges aren’t available yet. You can still join every discussion."
            else:
                try:
                    member = await guild.fetch_member(user.id)
                    if (member and member.id == user.id and not member.bot
                            and member.guild.id == settings.GUILD_ID):
                        message = await self._deliver(member, interaction.edit_original_response, private=True)
                        if message:
                            return message
                        error = "I couldn’t open the picker. Please try again in **#roles**."
                except discord.DiscordException:
                    error = "I couldn’t confirm your membership. Please try again in **#roles**."
        try:
            await interaction.edit_original_response(content=error, embed=None, view=None,
                                                     allowed_mentions=discord.AllowedMentions.none())
        except discord.DiscordException:
            pass  # Never fall back to posting in the channel.
        return None

    async def _deliver(self, member, deliver, *, private, joining=False):
        try:
            ids = _read()
            held = {r.id for r in member.roles}
            current = {name for name, rid in ids.items() if rid in held}
        except (OSError, ValueError):
            current = set()
        sight = self.sight if self.sight and self.sight.ready(self.client.get_guild(settings.GUILD_ID)) else None
        # A newcomer may still be answering at the door, so don't call the current roles their choice.
        asked = bool(joining and sight and await self._asked_by_discord(member.guild))
        view = Survey(self, member.id, current, private=private, joining=joining, asked=asked,
                      visible=sight.sees(member) if sight else None)
        try:
            view.message = await deliver(view=view, allowed_mentions=discord.AllowedMentions.none())
        except discord.DiscordException:
            view.stop()
            return None
        old = self._active.get(member.id)
        self._active[member.id] = view
        if old:
            old.stop()
            await old.dismiss("You opened a newer badge picker. This one is closed.")
        return view.message

    async def _apply(self, guild, user_id, original, choices):
        # A reaction and a menu save can arrive together for the same member.
        async with self._changes[user_id % len(self._changes)]:
            return await self._update(guild, user_id, original, choices)

    async def _update(self, guild, user_id, original, choices):
        # Determine deltas only within menus this member edited in this view.
        add, remove = set(), set()
        for group, selection in choices.items():
            if (type(group) is not int or not 0 <= group < len(GROUPS)
                    or not isinstance(selection, (set, frozenset))
                    or not selection.issubset(GROUPS[group])
                    or (group in SINGLE_CHOICE and len(selection) > 1)):
                return "Invalid badge selection. Nothing changed."
            if group not in SINGLE_CHOICE:
                add.update(selection - original)
                remove.update(original.intersection(GROUPS[group]) - selection)
        singles = SINGLE_CHOICE.intersection(choices)
        if not (add or remove or singles):
            return "You’re all set! No badges changed."
        if not _can_manage(guild):
            return "Koko can’t update badges yet. You can still join the conversation."
        # Fresh lookups, including categories, before any individual role write.
        member = await guild.fetch_member(user_id)
        if member.bot or member.id != user_id:
            return "Badges are only for current club members."
        if not member or member.id != user_id or member.bot or member.guild.id != settings.GUILD_ID:
            return "I couldn’t confirm your membership. Nothing changed."
        roles, channels = await asyncio.gather(guild.fetch_roles(), guild.fetch_channels())
        ids = _read()
        held = {r.id for r in member.roles}
        # Someone may have changed a single-choice badge while this picker was open.
        for group in singles:
            selection = choices[group]
            add.update(selection)
            remove.update(name for name in GROUPS[group] if name not in selection and ids.get(name) in held)
        safe = _safe(ids, roles, channels)
        if not (add | remove) <= safe.keys():
            return "One of those badges needs an organizer’s attention. Nothing changed."
        to_add = [safe[n] for n in add if safe[n].id not in held]
        to_remove = [safe[n] for n in remove if safe[n].id in held]
        if to_remove:
            await member.remove_roles(*to_remove, atomic=True, reason=REASON)
        if to_add:
            await member.add_roles(*to_add, atomic=True, reason=REASON)
        return "Done! Your profile badges are up to date."


class Menu(discord.ui.Select):
    QUESTIONS = ("What’s your community affiliation?", "What are your interests?",
                 "What would you like to do?", "Where do you stand on AI?")

    def __init__(self, index, current):
        self.index = index
        names = GROUPS[index]
        defaults = set(names) & current
        if index in SINGLE_CHOICE and len(defaults) > 1:
            # A moderator may have assigned multiple badges. Leave them alone until the member chooses.
            defaults.clear()
        options = [discord.SelectOption(label=name, value=name, default=name in defaults) for name in names]
        if index == 0:
            for option in options:
                option.description = "Self-reported community affiliation · visible badge"
            options.extend(discord.SelectOption(label=text, value=value, description="No affiliation badge")
                           for text, value in (("Not affiliated", "outside"), ("Prefer not to tell", "private")))
        elif index == 3:
            options[1].description = "I take a neutral position."
            options[2].description = "I’m still forming my opinion."
            options.append(discord.SelectOption(label="Prefer not to tell", value="private",
                                                 description="No stance badge"))
        else:
            options.append(discord.SelectOption(label="None · clear this section", value="none"))
        super().__init__(options=options, min_values=1, max_values=1 if index in SINGLE_CHOICE else len(names),
                         placeholder="Pick one" if index in SINGLE_CHOICE else "Pick any")

    async def callback(self, interaction):
        picked = set(self.values)
        if not picked or not picked <= {op.value for op in self.options} or (
                ("none" in picked or self.index in SINGLE_CHOICE) and len(picked) != 1):
            tip = "Pick one option." if self.index in SINGLE_CHOICE else "Pick None by itself to clear a section."
            await interaction.response.send_message(tip, ephemeral=True)
            return
        self.view.choices[self.index] = picked.intersection(GROUPS[self.index])
        # A privacy-button click re-renders this view. Preserve pending badge selections.
        for option in self.options:
            option.default = option.value in picked
        await interaction.response.defer()


class Press(discord.ui.Button):
    """A button whose handler lives on the form."""

    def __init__(self, handler, **options):
        super().__init__(**options)
        self.handler = handler

    async def callback(self, interaction):
        await self.handler(interaction)


def closed(text, guide=None):
    """What stays in place of a closed form. This kind of message can't hold plain content or an embed."""
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.TextDisplay(text))
    if guide:
        view.add_item(discord.ui.Container(discord.ui.TextDisplay(guide), accent_colour=BLUE))
    view.stop()  # Nothing to click, so Discord.py need not keep it.
    return view


class Survey(discord.ui.LayoutView):
    def __init__(self, owner, user_id, current, *, private=False, visible=None, joining=False, asked=False):
        super().__init__(timeout=840 if private else 900)
        # The original interaction expires after 15 minutes, even if the user is still active.
        self.deadline = time.monotonic() + 840 if private else None
        self.owner, self.user_id, self.original = owner, user_id, current
        self.message, self.choices = None, {}
        self.consent = None
        # None means untouched. Saving an untouched switch never changes a role.
        self.visible, self.sight_choice, self.asked = visible, None, asked
        # The chat guide of the welcome DM stays there when the form closes.
        self.guide = None
        if joining:
            sight = JOIN_GUIDE if asked else SIGHT_GUIDE if visible is not None else ""
            self.guide = (sight + "\n\n" + CHAT_GUIDE).strip()
        try:
            self.revision = owner.profiles.revision(user_id)
        except OSError:
            self.revision = False

        text, row, box = discord.ui.TextDisplay, discord.ui.ActionRow, discord.ui.Container
        plain = discord.ButtonStyle.secondary
        intro = [text(("# 🐳 Welcome to AI Buddies!" if joining else "# 🐳 Your AI Buddies roles") +
                      "\n*Anyone’s Intelligence*\n"
                      "I’m Koko. Everyone’s welcome, whether you support AI, "
                      "oppose it, take a neutral stance or are still deciding. "
                      "**Everything here is optional.** **Skip all** to jump right in.")]
        if joining:
            intro.append(text(CHAT_GUIDE))
        self.add_item(box(*intro, accent_colour=BLUE))
        badges = [text("## 🏷️ Badges\n"
                       "Self-reported, **visible to server members**, no extra access. Badge choices stay on Discord. "
                       "Untouched menus keep your badges. **Prefer not to tell** clears your affiliation or stance. "
                       "**None** clears your interests or goals.")]
        for i, question in enumerate(Menu.QUESTIONS):
            badges += [text(f"**{question}**"), row(Menu(i, current))]
        self.add_item(box(*badges, accent_colour=BLUE))
        # The two privacy choices sit right above Save, where Discord opens a new message.
        self.show_me = Press(self.see, label="AI Buddies can see me", emoji="👀")
        self.hide_me = Press(self.unsee, label="AI Buddies can’t see me", emoji="🙈")
        if visible is not None:
            self.add_item(box(text(SIGHT_QUESTION.format(now=AT_THE_DOOR if asked else SEEN if visible else UNSEEN)),
                              row(self.show_me, self.hide_me), accent_colour=YELLOW))
        self.allow_memory = Press(self.remember, label="Yes, remember", style=plain)
        self.decline_memory = Press(self.dont_remember, label="No thanks", style=plain)
        self.add_item(box(text(CONSENT_QUESTION), row(self.allow_memory, self.decline_memory), accent_colour=PINK))
        self.pending = text(UNSAVED)
        self.add_item(self.pending)
        self.save = Press(self.on_save, label="Save", style=discord.ButtonStyle.success)
        self.skip = Press(self.on_skip, label="Skip all", style=plain)
        self.add_item(row(self.save, self.skip))
        self.add_item(text(("-# Closes in 14 minutes" if private else "-# Closes after 15 minutes of inactivity") +
                           " · Reopen in #roles or DM Koko roles"))
        self._paint()

    async def interaction_check(self, interaction):
        guild = self.owner.client.get_guild(settings.GUILD_ID)
        location = _in_roles(interaction) if self.deadline is not None else interaction.guild_id is None
        if (location and interaction.user.id == self.user_id and not interaction.user.bot and
                self.owner._active.get(self.user_id) is self and guild and guild.id == settings.GUILD_ID):
            try:
                member = guild.get_member(self.user_id) or await guild.fetch_member(self.user_id)
                if (member and member.id == self.user_id and not member.bot and member.guild.id == guild.id
                        and self.owner._active.get(self.user_id) is self and not self.is_finished()):
                    if self.deadline is None:
                        return True
                    remaining = self.deadline - time.monotonic()
                    if remaining > 0:
                        self.timeout = remaining
                        return True
            except discord.DiscordException:
                pass
        await interaction.response.send_message("This picker is unavailable. " + AGAIN, ephemeral=True)
        return False

    def finish(self):
        if self.owner._active.get(self.user_id) is self:
            self.owner._active.pop(self.user_id)
        self.stop()

    async def dismiss(self, text):
        if self.message:
            try:
                await self.message.edit(view=closed(text, self.guide))
            except discord.DiscordException:
                pass

    async def on_timeout(self):
        self.finish()
        await self.dismiss("Your picker expired. No changes were made. " + AGAIN)

    def live(self):
        return not self.is_finished() and self.owner._active.get(self.user_id) is self

    def _paint(self):
        """Show the chosen buttons in colour and name every choice that still needs Save."""
        on, off = discord.ButtonStyle.primary, discord.ButtonStyle.secondary
        seen = self.visible if self.sight_choice is None else self.sight_choice
        self.show_me.style, self.hide_me.style = (on, off) if seen else (off, on)
        if self.asked and self.sight_choice is None:
            self.show_me.style = self.hide_me.style = off
        for item, value in ((self.allow_memory, True), (self.decline_memory, False)):
            item.style = on if self.consent is value else off
            item.emoji = "✅" if self.consent is value else None
        waiting = []
        if self.sight_choice is not None:
            waiting.append(SEEN if self.sight_choice else UNSEEN)
        if self.consent is not None:
            waiting.append("📝 **Yes, remember**" if self.consent else "📝 **No thanks**")
        self.pending.content = "Not saved yet: " + " · ".join(waiting) + ". Tap **Save**." if waiting else UNSAVED

    async def choose_sight(self, interaction, visible):
        if self.live():
            self.sight_choice = visible
            self._paint()
            await interaction.response.edit_message(view=self)

    async def see(self, interaction):
        await self.choose_sight(interaction, True)

    async def unsee(self, interaction):
        await self.choose_sight(interaction, False)

    async def save_sight(self, guild, interaction):
        if self.sight_choice is None:
            return ""
        return " " + (await self.owner.sight.choose(guild, self.user_id, self.sight_choice, interaction.id))[1]

    async def choose_memory(self, interaction, enabled):
        if self.live():
            # Tapping the selected option again clears the pending choice.
            self.consent = None if self.consent is enabled else enabled
            self._paint()
            await interaction.response.edit_message(view=self)

    async def remember(self, interaction):
        await self.choose_memory(interaction, True)

    async def dont_remember(self, interaction):
        await self.choose_memory(interaction, False)

    def save_memory(self):
        if self.consent is None:
            return ""
        try:
            store = self.owner.profiles
            if self.consent and self.revision != store.revision(self.user_id):
                return " Your profile changed while this form was open. DM **profile** to check it."
            return " " + store.manage(self.user_id, "on" if self.consent else "off")
        except (OSError, ValueError):
            return " I couldn’t save your memory choice. DM **profile** to check it."

    async def on_save(self, interaction):
        if not self.live() or interaction.user.id != self.user_id:
            return
        self.finish()
        await interaction.response.defer()
        memory = self.save_memory()
        guild = self.owner.client.get_guild(settings.GUILD_ID)
        sight = await self.save_sight(guild, interaction)
        try:
            text = await self.owner._apply(guild, self.user_id, self.original, self.choices)
        except (OSError, ValueError, discord.DiscordException):
            text = "I couldn’t finish the update. Reopen the picker to check your badges."
        await self.dismiss(text + sight + memory + " " + AGAIN)

    async def on_skip(self, interaction):
        if self.is_finished():
            return
        self.finish()
        await interaction.response.edit_message(view=closed("Welcome aboard! No changes made. " + AGAIN, self.guide))
