"""Owner controls for the 60-second responder. Never stores member data."""
import json
import os
import tempfile

import discord

import settings

COMMANDS = {"auto on", "auto off", "auto status", "auto all", "auto reset"}


class Channels:
    def __init__(self):
        self.path = settings.HOME / "auto-channels.json"
        self.all_public = False
        self.include = {settings.TEST_CHANNEL_ID} if settings.TEST_CHANNEL_ID else set()
        self.exclude = set()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data["guild"] != settings.GUILD_ID:
                return
            inc, exc = set(map(int,data["on"])), set(map(int,data["off"]))
            self.all_public = data["public"] is True
            self.include, self.exclude = inc, exc
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def enabled(self, channel):
        if (channel.id == settings.ROLES_CHANNEL_ID
                or not isinstance(channel, discord.TextChannel)
                or channel.type != discord.ChannelType.text
                or channel.guild.id != settings.GUILD_ID):
            return False
        if channel.id in self.exclude:
            return False
        if not self.all_public and channel.id not in self.include:
            return False
        # Visibility alone is insufficient. A staff bulletin can be public and
        # one bot may have a special posting exception, e.g. for a news brief.
        public = channel.permissions_for(channel.guild.default_role)
        return bool(public.send_messages and public.view_channel)

    def change(self, message, command):
        if (not message.guild or message.guild.id != settings.GUILD_ID
                or message.author.id != message.guild.owner_id
                or not isinstance(message.channel, discord.TextChannel)
                or message.channel.type != discord.ChannelType.text):
            return "Only the server owner can change this setting in a server text channel."
        cid = message.channel.id
        if cid == settings.ROLES_CHANNEL_ID and command == "auto on":
            return "This channel is reserved for role selection. One-minute replies stay off here."
        if command == "auto status":
            return ("The one-minute reply is " + ("on" if self.enabled(message.channel) else "off")
                    + " here. Public channel default is " + ("on." if self.all_public else "off."))
        public, inc, exc = self.all_public, self.include.copy(), self.exclude.copy()
        if command == "auto all":
            public = True
            answer = "One-minute replies are on in public text channels, except channels you turned off."
        elif command == "auto reset":
            public, inc, exc = False, set(), set()
            if settings.TEST_CHANNEL_ID:
                inc.add(settings.TEST_CHANNEL_ID)
                answer = "Only the configured test channel has one-minute replies enabled now."
            else:
                answer = "One-minute replies are off in all channels."
        elif command == "auto on":
            permissions = message.channel.permissions_for(message.guild.default_role)
            if not permissions.view_channel:
                return "Automatic replies stay off in private channels."
            if not permissions.send_messages:
                return "Automatic replies stay off in read-only channels."
            inc.add(cid)
            exc.discard(cid)
            answer = "One-minute replies are on here."
        elif command == "auto off":
            inc.discard(cid)
            exc.add(cid)
            answer = "One-minute replies are off here."
        else:
            return "Unknown setting."
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w",dir=self.path.parent,delete=False) as f:
                json.dump(dict(guild=settings.GUILD_ID,public=public,on=sorted(inc),off=sorted(exc)),f)
            os.replace(f.name,self.path)
        except OSError:
            return "I couldn't save that setting. No change was made."
        self.all_public, self.include, self.exclude = public, inc, exc
        if command in ("auto on", "auto all"):
            answer += " After 60 seconds of silence, DeepSeek may process an unanswered message and one bot may tag its author."
        return answer
