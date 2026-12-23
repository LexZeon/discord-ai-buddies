"""Verify that the sender, trigger and chat context belong to this Discord event."""
import asyncio
import json
import tempfile
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

import brain
import cast
import identity
import name_call
import profiles
import service
import settings
import test_auto_flow
import test_visibility


class Identity(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(home)))
        self.enterContext(patch.object(name_call,"decide",test_auto_flow.direct_fixture))
        # Use one clock for consent and incoming messages. Windows can round
        # utcnow() to a microsecond just before the preceding time.time().
        self.event_time = discord.utils.utcnow()
        self.enterContext(patch.object(profiles, "time", NS(time=lambda: self.event_time.timestamp())))
        self.squad = service.Squad(Mock())
        self.squad._sight = test_visibility.Everyone()
        self.addAsyncCleanup(self.squad._auto.close)
        self.squad._dedicated = set(range(6))
        self.squad._has_key = True
        self.complete = AsyncMock(return_value="Hey!")
        self.squad._voices = [brain.Conversation(self.complete, voice=i) for i in range(6)]
        self.squad._model = NS(complete=AsyncMock(return_value='{"reply":true}'))
        self.person = NS(id=101, bot=False, display_name="Example Member", name="sample_user")
        self.guild = NS(id=settings.GUILD_ID, me=object(), default_role=object())
        self.channel = Mock(spec=discord.TextChannel, id=settings.TEST_CHANNEL_ID,
                            type=discord.ChannelType.text, guild=self.guild)
        self.channel.name = "test-bot"
        self.channel.permissions_for.return_value = discord.Permissions(
            view_channel=True,send_messages=True,read_message_history=True)
        async def history(**kw):
            for item in self.prior:
                yield item
        self.channel.history = Mock(side_effect=history)
        self.prior = []
        self.mid = 88

    async def deliver(self, content, *, dm=None, mentions=()):
        self.mid += 1
        self.event_time += timedelta(milliseconds=100)
        self.squad._recent.clear()
        for v in self.squad._voices:
            v.last.clear()
        ch = Mock(spec=discord.DMChannel, id=901) if dm is not None else self.channel
        msg = NS(channel=ch, author=self.person, guild=None if dm is not None else self.guild,
                 mentions=[NS(id=uid) for uid in mentions], content=content, webhook_id=None,
                 reference=None, type=discord.MessageType.default, reply=AsyncMock(),
                 id=self.mid, created_at=self.event_time)
        for i in ([dm] if dm is not None else range(6)):
            await self.squad._handle(i, settings.APP_IDS[i], True, msg)
        await asyncio.gather(*self.squad._studies)
        msg.reply.assert_awaited_once()
        self.assertEqual(msg.reply.await_args.kwargs["allowed_mentions"].to_dict(), {"parse":[]})
        return msg.reply.await_args.args[0]

    def test_exact_questions_and_nonmatches(self):
        for text in ("who im i", "Who am I?", "whoami", "what's my name?", "my display name?",
                     "你知道我是谁吗", "我叫什么名字？", "我的昵称是什么", "我是谁"):
            self.assertEqual(identity.intent(text),"display",text)
        for text in ("my username?", "what's my Discord username", "and my handle?",
                     "what is my user name?", "我的用户名呢", "我的用户名是什么？"):
            self.assertEqual(identity.intent(text),"handle",text)
        for text in ("Who am I to judge?", "who is Mimi", "tell me their username",
                     "Do you know who I am talking about?", "我的名字是小明", "Who are you?", "who joined?"):
            self.assertIsNone(identity.intent(text),text)

    async def test_actual_typo_and_followup_never_send_account_name_to_model(self):
        self.assertIn("Example Member", await self.deliver("koko who im i"))
        self.assertIn("@sample_user", await self.deliver("and my username?"))
        self.squad._model.complete.assert_not_awaited()
        self.complete.assert_not_awaited()
        key = (settings.TEST_CHANNEL_ID,self.person.id)
        self.assertNotIn("sample_user",str(self.squad._voices[0].history[key]))
        self.assertNotIn("sample_user",str(self.squad._topics))
        await self.deliver("can you tell who wrote the earlier message?")
        self.assertNotIn("sample_user",str(self.complete.await_args))
        ctx = json.loads(self.complete.await_args.args[0][-2]["content"])
        self.assertEqual(ctx["trigger"],"follow_up")
        self.assertEqual(ctx["current_speaker"]["display_name"],"Example Member")

    async def test_six_characters_and_rename(self):
        replies = {await self.deliver(name + ", who am i?") for name in cast.EN}
        self.assertEqual(len(replies), 6)
        self.assertTrue(all("Example Member" in reply for reply in replies))
        self.person.display_name = "Blue Moon"
        self.assertIn("Blue Moon", await self.deliver("墨墨，我是谁？"))
        self.assertIn("Blue Moon", await self.deliver("what's my name?",dm=2))
        self.complete.assert_not_awaited()

    async def test_no_channel_context_in_dm_and_no_identity_for_private_room(self):
        await self.deliver("Tell me about otters.",dm=0)
        self.assertNotIn("Example Member", str(self.complete.await_args))
        self.channel.permissions_for.side_effect = lambda member: discord.Permissions(
            view_channel=member is self.guild.me,send_messages=True,read_message_history=True)
        await self.deliver("Mimi, what does the owl like?")
        self.channel.history.assert_not_called()
        self.assertNotIn("Example Member",str(self.complete.await_args))

    async def test_name_and_mention_routes_explain_who_said_what(self):
        self.prior = [NS(channel=self.channel,guild=self.guild,author=NS(id=201,bot=False,display_name="River"),
                         webhook_id=None,id=82,created_at=self.event_time,content="the red hat")]
        for text, mentions, trigger in (("Zeno, who chose the hat?", [], "name"),
                                       (f"<@{settings.APP_IDS[3]}> who said red?",[settings.APP_IDS[3]],"mention")):
            await self.deliver(text,mentions=mentions)
            req = self.complete.await_args.args[0]
            ctx = json.loads(req[-2]["content"])
            self.assertEqual(ctx["current_speaker"]["display_name"],"Example Member")
            self.assertEqual(ctx["recent_chat"][0]["display_name"],"River")
            self.assertEqual(ctx["recent_chat"][0]["text"],"the red hat")
            self.assertEqual(ctx["trigger"],trigger)
            self.assertNotIn("River",req[0]["content"])
            self.assertNotIn("Example Member",req[0]["content"])
