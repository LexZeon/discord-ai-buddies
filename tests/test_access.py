"""Exercise real event dispatch on an offline Discord client with fake guilds."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, AsyncMock, patch
import discord
import settings
import service
import test_service
import visibility


class Membership(unittest.IsolatedAsyncioTestCase):
    async def dispatch(self, status, text="hello", foreign=False):
        squad = service.Squad(Mock())
        squad._sight._ids = {visibility.VISIBLE: 901, visibility.HIDDEN: 902}
        fetch = AsyncMock(return_value=NS(id=101,bot=False,roles=[NS(id=901)]))
        guild = NS(id=settings.GUILD_ID,fetch_member=fetch)
        if status == "removed":
            fetch.side_effect = discord.NotFound(NS(status=404,reason="gone"), "gone")
        if status == "error":
            fetch.side_effect = discord.HTTPException(NS(status=503,reason="down"),"down")
        squad._answer=AsyncMock(return_value="local answer")
        channel = Mock(spec=discord.TextChannel if foreign else discord.DMChannel, id=22)
        message = test_service.message(text, id=33, guild=NS(id=880) if foreign else None, channel=channel)
        if "<@77>" in text:
            message.content = text.replace("<@77>",f"<@{settings.APP_IDS[0]}>")
            message.mentions = [NS(id=settings.APP_IDS[0])]
        async def start(client, token):
            client._connection.user=NS(id=settings.APP_IDS[0])
            client.get_guild=Mock(return_value=None if status=="no guild" else guild)
            await client.on_message(message)
        with patch.object(discord.Client,"start",start):
            await squad.run(("dummy","offline"))
        return fetch, squad._answer, message.reply

    async def test_foreign_guild_message_is_ignored(self):
        for text in ("<@77> Hello", "Koko, hello", "ordinary question", "Koko brief"):
            check, answer, reply=await self.dispatch("member",text,True)
            check.assert_not_awaited()
            answer.assert_not_awaited()
            reply.assert_not_awaited()

    async def test_dm_requires_current_membership(self):
        for status in ("removed","error","no guild"):
            with self.subTest(status=status):
                _, answer, _=await self.dispatch(status)
                answer.assert_not_awaited()

    async def test_verified_dm(self):
        check, answer, reply=await self.dispatch("member")
        check.assert_awaited_once_with(101)
        answer.assert_awaited_once()
        reply.assert_awaited_once()
