"""Koko's public, opt-in reactions for interests and goals only."""
import asyncio
import discord
import settings
import welcome


def _key(emoji):
    return str(emoji).replace("\ufe0f", "")


ICONS = {
    1: ("🔬", "💻", "🎨", "🚀", "🛡️", "⚖️", "🔭"),
    2: ("📚", "🤝", "🛠️", "🎬", "📅"),
}
HEADINGS = {1: "## What interests you?", 2: "## What would you like to do?"}
CHOICES = {group: dict(zip(icons, welcome.GROUPS[group], strict=True))
           for group, icons in ICONS.items()}


def body(group):
    legend = "\n".join(f"{emoji}  {name}" for emoji, name in CHOICES[group].items())
    return (HEADINGS[group] + "\n" + legend
            + "\n\nWhile Koko is online, react to add a role or remove your reaction to drop it. Pick as many as you like. "
              "Reactions are public. For a private form, use **Edit my roles**.")


class Boards:
    def __init__(self, onboarding):
        self.onboarding = onboarding
        self._published = {}
        self._setup = asyncio.Lock()

    async def ensure(self):
        async with self._setup:
            client = self.onboarding.client
            channel = client.get_channel(settings.ROLES_CHANNEL_ID)
            if (not client.user or client.user.id != settings.APP_IDS[0] or not channel
                    or channel.id != settings.ROLES_CHANNEL_ID or channel.guild.id != settings.GUILD_ID
                    or not self.onboarding.ready(channel.guild)):
                return False
            perms = channel.permissions_for(channel.guild.me)
            if not (perms.add_reactions and perms.read_message_history and perms.send_messages):
                return False
            try:
                found = {}
                async for msg in channel.history(limit=100, oldest_first=True):
                    if msg.author.id != client.user.id:
                        continue
                    for group in CHOICES:
                        if msg.content == body(group):
                            found.setdefault(group, msg)
                for group, icons in ICONS.items():
                    msg = found.get(group)
                    if msg is None:
                        msg = await channel.send(body(group), allowed_mentions=discord.AllowedMentions.none())
                    self._published[group] = msg.id
                    present = {_key(r.emoji) for r in msg.reactions if r.me}
                    for emoji in icons:
                        if _key(emoji) not in present:
                            await msg.add_reaction(emoji)
                return True
            except discord.DiscordException:
                return False

    async def handle(self, event, added):
        client = self.onboarding.client
        if (event.guild_id != settings.GUILD_ID or event.channel_id != settings.ROLES_CHANNEL_ID
                or not client.user or client.user.id != settings.APP_IDS[0]
                or event.user_id in settings.APP_IDS
                or getattr(getattr(event, "member", None), "bot", False)
                or getattr(event, "burst", False)):
            return
        group = next((g for g, mid in self._published.items() if mid == event.message_id), None)
        if group not in CHOICES:
            return
        badge = next((name for icon, name in CHOICES[group].items() if _key(icon) == _key(event.emoji)), None)
        guild = client.get_guild(settings.GUILD_ID)
        if badge is None or not guild or not self.onboarding.ready(guild):
            return
        # Apply a delta of just one badge, preserving the rest of the member's selections.
        before, after = (set(), {badge}) if added else ({badge}, set())
        return await self.onboarding._apply(guild, event.user_id, before, {group: after})
