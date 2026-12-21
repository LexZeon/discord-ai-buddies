import asyncio
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

import discord
import reaction_roles as rr
import settings
import welcome


class TestReactions(IsolatedAsyncioTestCase):
    def setUp(self):
        self.messages = []
        self.me = NS(id=settings.APP_IDS[0])
        self.guild = NS(id=settings.GUILD_ID, me=self.me)
        self.perms = discord.Permissions.all()
        async def history(**kwargs):
            for m in self.messages:
                yield m
        async def send(text, **kwargs):
            m = NS(id=len(self.messages)+101, content=text, author=self.me, reactions=[])
            async def add(emoji):
                m.reactions.append(NS(me=True, emoji=emoji))
            m.add_reaction = AsyncMock(side_effect=add)
            self.messages.append(m)
            return m
        self.channel = NS(id=settings.ROLES_CHANNEL_ID, guild=self.guild, history=history,
                          send=AsyncMock(side_effect=send), permissions_for=lambda _:self.perms)
        self.client = NS(user=self.me, get_channel=Mock(return_value=self.channel),
                         get_guild=Mock(return_value=self.guild))
        self.picker = NS(client=self.client, ready=Mock(return_value=True), _apply=AsyncMock())
        self.board = rr.Boards(self.picker)

    def event(self, **kw):
        return NS(**dict(dict(guild_id=settings.GUILD_ID,channel_id=settings.ROLES_CHANNEL_ID,
              message_id=101, emoji="🔬", user_id=12), **kw))

    async def test_two_posts_and_twelve_reactions_once(self):
        await asyncio.gather(self.board.ensure(), self.board.ensure())
        self.assertTrue(await rr.Boards(self.picker).ensure())
        self.assertEqual(self.channel.send.await_count, 2)
        self.assertEqual([len(m.reactions) for m in self.messages], [7,5])
        self.assertEqual(set(rr.CHOICES[1].values()), set(welcome.INTERESTS))
        self.assertEqual(set(rr.CHOICES[2].values()), set(welcome.GOALS))
        for c in self.channel.send.await_args_list:
            self.assertEqual(c.kwargs["allowed_mentions"].to_dict(), {"parse":[]})
        self.messages[0].reactions.pop()
        await self.board.ensure()
        self.assertEqual(len(self.messages[0].reactions), 7)

    async def test_grant_and_revoke_one_at_a_time(self):
        await self.board.ensure()
        await self.board.handle(self.event(),True)
        self.picker._apply.assert_awaited_once_with(self.guild,12,set(),{1:{"AI Research"}})
        await self.board.handle(self.event(message_id=102,emoji="🛠"),False)
        self.picker._apply.assert_awaited_with(self.guild,12,{"Build a Project"},{2:set()})

    async def test_no_permission_no_message(self):
        self.perms.add_reactions=False
        self.assertFalse(await self.board.ensure())
        self.assertFalse(self.messages)

    async def test_only_matching_message_and_real_members(self):
        await self.board.ensure()
        for change in (dict(guild_id=34),dict(channel_id=1),dict(message_id=222),
                       dict(emoji="🛠️"),dict(user_id=self.me.id),dict(member=NS(bot=True)),
                       dict(emoji="🚫"),dict(burst=True)):
            await self.board.handle(self.event(**change),True)
        self.picker._apply.assert_not_awaited()
