"""Offline club join dispatch. No API connections or real Discord sends."""
import asyncio
from datetime import timedelta
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

import cast
import greetings
import nearby
import service
import settings


class Greetings(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.enterContext(patch.object(settings, "HOME", Path(home.name)))
        self.squad = service.Squad(Mock())
        self.squad._has_key = False
        self.greet = self.squad._greeter
        self.now = discord.utils.utcnow()
        self.channels = []
        for i, uid in enumerate(settings.APP_IDS):
            bot = NS(id=uid, bot=True)
            guild = NS(id=settings.GUILD_ID, me=bot, default_role=object(),
                       onboarding=AsyncMock(return_value=NS(enabled=False, prompts=[])))
            channel = Mock(spec=discord.TextChannel, id=settings.GENERAL_CHANNEL_ID,
                           type=discord.ChannelType.text, guild=guild, send=AsyncMock())
            channel.permissions_for.return_value = discord.Permissions(
                view_channel=True, send_messages=True, read_message_history=True)
            self.channels.append(channel)
            self.greet.clients[i] = NS(user=bot, is_ready=Mock(return_value=True),
                                        get_channel=Mock(return_value=channel))
        self.addAsyncCleanup(self.squad._auto.close)

    def notice(self, uid=3456, channel=0, mid=12345, **values):
        ch = self.channels[channel]
        author = NS(id=uid, bot=False, display_name="@everyone **hello**", guild=ch.guild,
                    joined_at=self.now)
        return NS(**dict(dict(guild=ch.guild, channel=ch, author=author, id=mid, webhook_id=None,
                              type=discord.MessageType.new_member, created_at=self.now, content=""), **values))

    def sent(self):
        return [(i, call) for i,ch in enumerate(self.channels) for call in ch.send.await_args_list]

    async def test_six_gateway_copies_and_member_event_produce_one_named_reply(self):
        await asyncio.gather(*[self.squad._handle(i, uid, True, self.notice(channel=i))
                               for i, uid in enumerate(settings.APP_IDS)])
        first = self.notice().author
        self.assertTrue(self.greet.first_join(first))
        self.assertFalse(self.greet.first_join(first))
        await self.greet.fallback(first.id)
        (idx, result), = self.sent()
        self.assertIn(result.args[0], [msg.format(who="<@3456>") for msg in greetings.LINES[idx]])
        self.assertNotIn("@everyone", result.args[0])
        self.assertEqual(result.kwargs["reference"].message_id, 12345)
        self.assertEqual(result.kwargs["reference"].channel_id, settings.GENERAL_CHANNEL_ID)
        self.assertFalse(result.kwargs["mention_author"])
        self.assertEqual(result.kwargs["allowed_mentions"].to_dict(), {"parse": []})
        self.assertFalse(self.squad._auto._tasks)

    async def test_each_character_can_be_selected_and_each_line_has_one_recipient(self):
        self.assertEqual(len(greetings.LINES), len(cast.EN))
        pool = self.greet.clients.copy()
        for i, variants in enumerate(greetings.LINES):
            self.assertGreaterEqual(len(set(variants)), 4)
            for line in variants:
                self.assertEqual(line.count("{who}"), 1)
                self.assertNotIn("@", line)
            self.greet.clients = {i: pool[i]}
            await self.greet.notice(self.notice(uid=660+i))
        self.assertEqual([i for i,_ in self.sent()], list(range(6)))
        current = self.notice(mid=99999)
        for idx, call in self.sent():
            self.assertIn(f"<@{660+idx}>", call.args[0])
            bot_message = self.notice(content=call.args[0], author=pool[idx].user,
                                      type=discord.MessageType.reply)
            self.assertEqual(nearby.select([bot_message],current,include_others=True), [])

    async def test_distinct_people_no_crossed_names_even_in_flight(self):
        pending = asyncio.Event()
        release = asyncio.Event()
        async def send(*a,**kw):
            pending.set()
            await release.wait()
        self.greet.clients = {4:self.greet.clients[4]}
        self.channels[4].send.side_effect = send
        task = asyncio.create_task(self.greet.notice(self.notice(95)))
        await asyncio.wait_for(pending.wait(),1)
        await asyncio.wait_for(self.greet.notice(self.notice(95)), 1)
        release.set()
        await task
        await self.greet.notice(self.notice(96, mid=12346))
        self.assertEqual(len(self.sent()), 2)
        for index, uid in enumerate([95,96]):
            call = self.sent()[index][1]
            self.assertEqual(call.kwargs["reference"].message_id,12345+index)
            self.assertIn(f"<@{uid}>", call.args[0])

    async def test_system_notice_wins_during_member_grace_period(self):
        async def announce(_):
            await self.greet.notice(self.notice())
        with patch.object(greetings, "sleep", side_effect=announce):
            await self.greet.fallback(3456)
        (_, result), = self.sent()
        self.assertIsNotNone(result.kwargs["reference"])

    async def test_member_only_and_late_system_message(self):
        with patch.object(greetings,"sleep",AsyncMock()):
            await self.greet.fallback(3456)
        await self.greet.notice(self.notice())
        (_, result), = self.sent()
        self.assertIn("<@3456>", result.args[0])
        self.assertIsNone(result.kwargs["reference"])

    async def test_no_spoofed_joins_bots_old_notices_or_foreign_servers(self):
        for change in (dict(guild=None),dict(guild=NS(id=1)),dict(webhook_id=123),
                       dict(author=NS(id=9,bot=True)),dict(type=discord.MessageType.default),
                       dict(created_at=self.now-timedelta(seconds=301))):
            await self.greet.notice(self.notice(**change))
        await self.greet.notice(self.notice(uid=settings.APP_IDS[0]))
        self.channels[0].id = settings.ROLES_CHANNEL_ID
        await self.greet.notice(self.notice())
        self.assertFalse(self.sent())
        human = self.notice().author
        human.joined_at = self.now-timedelta(seconds=350)
        self.assertFalse(self.greet.first_join(human))

    async def test_offline_mismatched_and_inaccessible_channels_never_selected(self):
        self.greet.clients[0].is_ready.return_value = False
        self.greet.clients[1].user = NS(id=1)
        self.channels[2].permissions_for.return_value.send_messages = False
        self.channels[3].permissions_for.return_value.view_channel = False
        self.channels[4].permissions_for.side_effect = lambda member: discord.Permissions(
            view_channel=True, send_messages=member is self.channels[4].guild.me,read_message_history=True)
        self.channels[5].type = discord.ChannelType.news
        await self.greet.notice(self.notice())
        self.assertFalse(self.sent())
        self.channels[5].type = discord.ChannelType.text
        await self.greet.notice(self.notice())
        self.assertEqual([i for i,_ in self.sent()], [5])

    async def test_uncertain_post_not_retried_and_dedupe_expires(self):
        for ch in self.channels:
            ch.send.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            await self.greet.notice(self.notice())
        await self.greet.notice(self.notice())
        await self.greet.fallback(3456)
        self.assertEqual(len(self.sent()), 1)
        self.greet.first_join(self.notice().author)
        self.greet._joins[3456] = self.greet._sent[3456] = 0
        self.greet.purge()
        self.assertFalse(self.greet._joins or self.greet._sent)

    async def test_stop_while_waiting_does_not_emit_fallback(self):
        async def halt(_):
            await self.squad.stop()
        with patch.object(greetings, "sleep", side_effect=halt):
            await self.greet.fallback(3456)
        await self.squad._handle(0, settings.APP_IDS[0], True, self.notice())
        self.assertFalse(self.sent())

    async def test_closed_private_messages_do_not_block_public_welcome(self):
        member = self.notice().author
        async def start(client, token):
            client._connection.user = NS(id=settings.APP_IDS[0])
            self.squad._welcome.ready = Mock(return_value=True)
            self.squad._welcome.send = AsyncMock(return_value=False)
            await client.on_member_join(member)
            await client.on_member_join(member)
            self.squad._welcome.send.assert_awaited_once_with(member, joining=True)
        with patch.object(discord.Client,"start",start), patch.object(greetings,"sleep",AsyncMock()):
            await self.squad._serve(0, "offline", True, True)
        self.assertEqual(len(self.sent()),1)
        self.assertFalse(self.squad._handlers)
