"""Persistent #roles entry point. Only the member who clicks sees the form."""
import asyncio

import discord

import settings

BUTTON_ID = "ai-buddies:edit-roles:v1"
INTRO = (
    "## Choose your roles\n"
    "Here for the research, the art, a startup idea, or a debate about whether AI belongs at all? "
    "You’re welcome here.\n\n"
    "**Affiliation** · Choose University Student or University Staff if either applies to you.\n"
    "**Interests & goals** · Pick as many as you like.\n"
    "**Your view on AI** · Choose Pro-AI, Neutral, Undecided, or Against AI. "
    "Neutral means you take no side. Undecided means you’re still thinking it over.\n\n"
    "Every question is optional. Only you see the form. Saved badges appear on your profile "
    "and grant no extra access. You can change or remove them here anytime."
)


class Entry(discord.ui.View):
    def __init__(self, onboarding):
        super().__init__(timeout=None)
        self.onboarding = onboarding
        self.mid = None
        self.lock = asyncio.Lock()
        self.registered = False

    @discord.ui.button(label="Edit my roles", style=discord.ButtonStyle.primary, custom_id=BUTTON_ID)
    async def launch(self, interaction, button):
        if (interaction.guild_id != settings.GUILD_ID
                or interaction.channel_id != settings.ROLES_CHANNEL_ID
                or not interaction.message or interaction.message.id != self.mid
                or interaction.message.author.id != settings.APP_IDS[0]):
            await interaction.response.send_message("Use the current button in #roles.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        await self.onboarding.open_private(interaction)

    async def ensure(self):
        """A reconnect should reuse the original message and register its button."""
        async with self.lock:
            client = self.onboarding.client
            channel = client.get_channel(settings.ROLES_CHANNEL_ID)
            if (not client.user or client.user.id != settings.APP_IDS[0] or not channel
                    or channel.id != settings.ROLES_CHANNEL_ID or channel.guild.id != settings.GUILD_ID
                    or not self.onboarding.ready(channel.guild)):
                return False
            if self.mid:
                return True
            if not self.registered:
                client.add_view(self)
                self.registered = True
            try:
                async for message in channel.history(limit=100, oldest_first=True):
                    if (message.author.id == client.user.id and
                            any(getattr(item, "custom_id", None) == BUTTON_ID
                                for row in message.components for item in getattr(row, "children", ()))):
                        self.mid = message.id
                        return True
                message = await channel.send(INTRO, view=self,
                                             allowed_mentions=discord.AllowedMentions.none())
                self.mid = message.id
                return True
            except discord.DiscordException:
                return False
