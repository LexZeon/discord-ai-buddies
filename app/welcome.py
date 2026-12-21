"""Koko’s private onboarding form. Optional badges and separate profile consent."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time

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
    "**Chatting with the bots**\n"
    "Say a bot’s name, @mention them or send a DM. In public chat you can also use **Reply** "
    "on a bot’s message, even with the ping off. After each reply in a channel, "
    "you can follow up for 3 minutes without calling their name again. Say **stop** to end the chat.\n\n"
    "In public chat, a bot can @ one other AI Buddy for a second take. Follow-ups go to the last "
    "bot that answered you. Private chats stay with the bot you messaged.\n\n"
    "DeepSeek processes chats and may check follow-ups. It can check a bot’s name anywhere in a "
    "public message to decide who should answer, if anyone. For short reactions in public chat, "
    "it may choose silence, one emoji or a short line. Public replies can use your display name, "
    "channel and up to 8 posts from the same public text channel in the last 5 minutes, including "
    "other members’ messages, display names, times and who replied to whom. Questions about arrivals "
    "can include a public join notice. Keep sensitive details out of chat.\n\n"
    "In public text channels with auto-replies enabled (except **#roles**), an unanswered message "
    "may be processed after one minute and one bot may tag you. Add **no reply** to skip "
    "plain-name checks and the automatic ping, and keep that message out of nearby context.\n\n"
    "**Personal memory is off by default.** DM any bot **profile** to view yours, **profile on** to "
    "opt in, **profile off** to pause or **profile delete** to erase it and turn it off."
)
CONSENT_QUESTION = (
    "**5 · Can we remember your interests, preferences and everyday moments?**\n"
    "If you opt in, the six bots share one locally encrypted note (up to 1,000 UTF-8 bytes). "
    "It can include small things like a snack you tried or a project you finished. "
    "Only your own public chats with a bot can update it automatically. Only chats you trigger "
    "send your note to DeepSeek, including DMs. This choice is private and gives you no badge.\n"
    "Choose **Yes, remember** or **No thanks**, then **Save**. Off by default. "
    "**No thanks** pauses an existing note. Leave blank to keep your setting. **Skip all** discards changes.\n"
    "Changed your mind? DM any bot **profile on** or **profile off** anytime."
)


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
    settings.HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=settings.HOME, delete=False) as f:
        json.dump(data, f)
    os.replace(f.name, _registry())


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
    def __init__(self, client, *, profile_store=None):
        self.client = client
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
        view = Survey(self, member.id, current, private=private)
        intro = discord.Embed(
            title="🐳  Welcome to AI Buddies!" if joining else "🐳  AI Buddies badges",
            description=(
                "*Anyone’s Intelligence*\n\n"
                "I’m Koko. Everyone’s welcome, whether you support AI, "
                "oppose it, take a neutral stance or are still deciding. **Skip all** to jump right in.\n\n"
                "**All five questions are optional.** Pick one affiliation and one stance at most, "
                "plus any interests and goals. Badges are self-reported, **visible to server members** "
                "and give no extra access. Badge choices stay on Discord.\n\n"
                "Untouched menus keep your badges. **Prefer not to tell** clears your affiliation or stance. "
                "**None** clears your interests or goals."),
            colour=0x347FDA)
        if joining:
            # Keep the guide on the original welcome DM when the temporary menus close.
            view.closed_embed = discord.Embed(title=intro.title, description=CHAT_GUIDE, colour=intro.colour)
            intro.description += "\n\n" + CHAT_GUIDE
        intro.description += "\n\n" + CONSENT_QUESTION
        duration = "Closes in 14 minutes" if private else "Closes after 15 minutes of inactivity"
        intro.set_footer(text=duration + "   ·   Reopen in #roles or DM Koko roles")
        try:
            view.message = await deliver(embed=intro, view=view, allowed_mentions=discord.AllowedMentions.none())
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
        super().__init__(row=index, options=options, min_values=1,
                         max_values=1 if index in SINGLE_CHOICE else len(names),
                         placeholder=("1   ·   What’s your community affiliation?",
                                      "2   ·   What are your interests?",
                                      "3   ·   What would you like to do?",
                                      "4   ·   Where do you stand on AI?")[index])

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


class Survey(discord.ui.View):
    def __init__(self, owner, user_id, current, *, private=False):
        super().__init__(timeout=840 if private else 900)
        # The original interaction expires after 15 minutes, even if the user is still active.
        self.deadline = time.monotonic() + 840 if private else None
        self.owner, self.user_id, self.original = owner, user_id, current
        self.message, self.choices = None, {}
        self.closed_embed = None
        self.consent = None
        try:
            self.revision = owner.profiles.revision(user_id)
        except OSError:
            self.revision = False
        for i in range(len(GROUPS)):
            self.add_item(Menu(i, current))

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
                await self.message.edit(content=text, embed=self.closed_embed, view=None)
            except discord.DiscordException:
                pass

    async def on_timeout(self):
        self.finish()
        await self.dismiss("Your picker expired. No changes were made. " + AGAIN)

    async def choose_memory(self, interaction, enabled):
        if self.is_finished() or self.owner._active.get(self.user_id) is not self:
            return
        # Tapping the selected option again clears the pending choice.
        self.consent = None if self.consent is enabled else enabled
        for item, value in ((self.allow_memory, True), (self.decline_memory, False)):
            selected = self.consent is value
            item.style = discord.ButtonStyle.primary if selected else discord.ButtonStyle.secondary
            item.emoji = "✅" if selected else None
        await interaction.response.edit_message(view=self)

    @discord.ui.button(label="Yes, remember", style=discord.ButtonStyle.secondary, row=4)
    async def allow_memory(self, interaction, button):
        await self.choose_memory(interaction, True)

    @discord.ui.button(label="No thanks", style=discord.ButtonStyle.secondary, row=4)
    async def decline_memory(self, interaction, button):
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

    @discord.ui.button(label="Save", style=discord.ButtonStyle.success, row=4)
    async def save(self, interaction, button):
        if (self.is_finished() or self.owner._active.get(self.user_id) is not self
                or interaction.user.id != self.user_id):
            return
        self.finish()
        await interaction.response.defer()
        memory = self.save_memory()
        try:
            guild = self.owner.client.get_guild(settings.GUILD_ID)
            text = await self.owner._apply(guild, self.user_id, self.original, self.choices)
        except (OSError, ValueError, discord.DiscordException):
            text = "I couldn’t finish the update. Reopen the picker to check your badges."
        await self.dismiss(text + memory + " " + AGAIN)

    @discord.ui.button(label="Skip all", style=discord.ButtonStyle.secondary, row=4)
    async def skip(self, interaction, button):
        if self.is_finished():
            return
        self.finish()
        await interaction.response.edit_message(
            content="Welcome aboard! No changes made. " + AGAIN, view=None, embed=self.closed_embed)
