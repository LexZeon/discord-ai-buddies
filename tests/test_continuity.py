"""Real conversation edge cases. Offline, with a fake clock and six event recipients."""
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import discord

import brain
import service
import settings
import test_conversation_flow


BRIEF = ("**🐟 Big Fish · AI Digest · 2026-12-20**\n\n"
         "**Learning from a tiny dataset**\nA small data challenge.\n"
         "Journal · 2026-12-18 · <https://example.org/first>\n\n"
         "**Puffin avatars**\nThe team painted the rain boots yellow.\n"
         "Studio · 2026-12-20 · <https://example.org/second>\n\n"
         "**Big Fish asks**  Which detail would you test?")


class Continuity(unittest.IsolatedAsyncioTestCase):
    deliver = test_conversation_flow.ConversationFlow.deliver

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(folder)))
        test_conversation_flow.ConversationFlow.setUp(self)
        self.addAsyncCleanup(self.squad._auto.close)

    async def test_reaction_is_silent_but_not_a_goodbye(self):
        await self.deliver("Rika, who are you?")
        for text in ("🤯", "😭😭", "🫶🏽", "👍", "🧑‍💻", "❤️", "ok"):
            self.assertIsNone(await self.deliver(text))
        self.judge.assert_not_awaited()
        self.chat[1].assert_awaited_once()
        self.assertEqual("Answer from Rika", await self.deliver("who is Grok"))
        self.assertEqual(1, self.judge.await_count)

    async def test_reaction_does_not_start_or_extend_conversation(self):
        self.assertIsNone(await self.deliver("🤯"))
        self.assertIsNone(await self.deliver("why?"))
        await self.deliver("Zeno, pick one.")
        self.assertIsNone(await self.deliver("👍", delay=176))
        self.assertIsNone(await self.deliver("why?", delay=5))
        await self.deliver("Rika, why?")
        self.assertIsNone(await self.deliver("🤯", user=12))
        self.assertIsNone(await self.deliver("why?"))
        self.judge.assert_not_awaited()

    async def test_opt_out_never_enters_followup_classifier(self):
        for text in ("no reply", "I have an idea, no reply please.", "这个就不用回啦", "Don't reply, just thinking."):
            with self.subTest(text=text):
                await self.deliver("Niko, pick a fruit.")
                self.assertIsNone(await self.deliver(text))
                self.assertIsNone(await self.deliver("why?"))
        self.judge.assert_not_awaited()

    async def test_meme_checks_content_without_a_false_name_cue(self):
        self.chat[1].return_value = "The puffin wears yellow rain boots."
        await self.deliver("Rika, describe the mascot.")
        await self.deliver("Grok, is this true?")
        msg = self.chat[1].await_args.args[0]
        self.assertNotIn("grok", msg[-1]["content"].casefold())
        self.assertIn("yellow rain boots", str(msg))
        await self.deliver("who is Grok")
        self.assertEqual("who is Grok", self.chat[1].await_args.args[0][-1]["content"])

    async def test_brief_can_be_queried_without_a_second_wake_word(self):
        for i, text in enumerate(("Koko brief", "大肥鱼 早报")):
            with self.subTest(command=text):
                cid = 200 + i
                self.squad._brief = AsyncMock(return_value=BRIEF)
                sent = await self.deliver(text, cid=cid)
                self.assertEqual(sent, BRIEF)
                answer = await self.deliver("Which color did the second team use?", cid=cid)
                self.assertEqual(answer, "Answer from Koko")
                prompt = self.chat[0].await_args.args[0]
                self.assertIn("painted the rain boots yellow", str(prompt))
                self.assertNotIn("painted the rain boots yellow", prompt[0]["content"])
                self.assertNotIn("https://", str(self.judge.await_args))
                self.assertIsNone(await self.deliver("why?", cid=cid, delay=181))

    async def test_no_brief_session_for_unavailable_news(self):
        self.squad._brief = AsyncMock(return_value="No stories right now.")
        await self.deliver("Koko brief")
        self.assertIsNone(await self.deliver("why?"))
        self.chat[0].assert_not_awaited()

    async def test_stop_and_forget_after_brief(self):
        self.squad._brief = AsyncMock(return_value=BRIEF)
        await self.deliver("Koko brief")
        self.assertIsNone(await self.deliver("stop"))
        self.assertIsNone(await self.deliver("why?"))
        await self.deliver("Koko forget")
        await self.deliver("Koko, what do you remember?")
        self.assertNotIn("Puffin avatars", str(self.chat[0].await_args))

    async def test_dm_brief_never_arms_a_guild_route(self):
        self.squad._brief = AsyncMock(return_value=BRIEF)
        await self.deliver("brief", dm=0)
        self.assertIsNone(await self.deliver("why?"))
        await self.deliver("Any thoughts on the second one?", dm=0)
        self.assertIn("Puffin avatars", str(self.chat[0].await_args))
        await self.deliver("Koko, hello")
        self.assertNotIn("Puffin avatars", str(self.chat[0].await_args))

    async def test_short_acknowledgement_does_not_override_stop(self):
        for text in ("Stop 👋", "bye", "先不聊了", "Thanks!"):
            await self.deliver("Mimi, hello")
            await self.deliver(text)
            self.assertIsNone(await self.deliver("🤯"))
            self.assertIsNone(await self.deliver("why?"))
        self.judge.assert_not_awaited()

    async def test_dont_attach_cached_news_to_unrelated_chats(self):
        self.squad._cache[brain.now().date().isoformat(), "en"] = BRIEF
        await self.deliver("Koko brief")
        await self.deliver("Koko, hi", user=44)
        self.assertNotIn("Puffin avatars", str(self.chat[0].await_args))
        await self.deliver("Koko, hello", cid=87)
        self.assertNotIn("Puffin avatars", str(self.chat[0].await_args))
        await self.deliver("Hey", dm=0)
        self.assertNotIn("Puffin avatars", str(self.chat[0].await_args))

    async def test_public_only_excludes_a_newly_private_test_channel(self):
        ch = Mock(spec=discord.TextChannel, id=settings.TEST_CHANNEL_ID,
                  type=discord.ChannelType.text, guild=NS(id=settings.GUILD_ID,default_role=object()))
        self.squad._channels.all_public = True
        ch.permissions_for.return_value = discord.Permissions(view_channel=False, send_messages=True)
        self.assertFalse(self.squad._channels.enabled(ch))
        ch.permissions_for.return_value.view_channel = True
        self.assertTrue(self.squad._channels.enabled(ch))


class ConnectionRecovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(folder)))
        self.notes = Mock()
        self.squad = service.Squad(self.notes)
        self.squad._has_key = True
        self.addAsyncCleanup(self.squad._auto.close)

    async def test_temporary_failure_retries_without_changing_intents(self):
        self.squad._serve = AsyncMock(side_effect=[aiohttp.ClientConnectionError(), TimeoutError(), None])
        with patch.object(service.asyncio, "sleep", AsyncMock()) as sleep:
            await self.squad._connect(1, "offline")
        self.assertEqual(self.squad._serve.await_count, 3)
        self.assertTrue(all(call.args[2:] == (True, False) for call in self.squad._serve.await_args_list))
        self.assertEqual(sleep.await_count, 2)
        self.assertGreater(sleep.await_args_list[1].args[0], sleep.await_args_list[0].args[0])

    async def test_login_or_bad_request_is_not_retried(self):
        for error in (discord.LoginFailure("bad token"),
                      discord.HTTPException(NS(status=403,reason="forbidden"), "denied")):
            self.squad._serve = AsyncMock(side_effect=error)
            await self.squad._connect(1, "offline")
            self.squad._serve.assert_awaited_once()

    async def test_stop_during_retry_prevents_a_new_login(self):
        self.squad._serve = AsyncMock(side_effect=[TimeoutError(), None])
        async def stop(_):
            self.squad._closing = True
        with patch.object(service.asyncio, "sleep", stop):
            await self.squad._connect(1, "offline")
        self.squad._serve.assert_awaited_once()

    async def test_retry_after_server_outage_has_a_bounded_wait(self):
        temporary = discord.HTTPException(NS(status=502, reason="bad gateway"), "unavailable")
        self.squad._serve = AsyncMock(side_effect=[temporary] * 12 + [None])
        with patch.object(service.asyncio, "sleep", AsyncMock()) as sleep:
            await self.squad._connect(0, "offline")
        self.assertEqual(self.squad._serve.await_count, 13)
        self.assertEqual(12, sleep.await_count)
        self.assertTrue(all(0 < call.args[0] <= 60 for call in sleep.await_args_list))

    async def test_recovering_gateway_has_accurate_status(self):
        bot_id = settings.APP_IDS[1]
        async def start(client, token):
            client._connection.user = NS(id=bot_id)
            client.get_guild = Mock(return_value=NS(id=settings.GUILD_ID))
            await client.on_ready()
            self.assertIn(1, self.squad._listeners)
            await client.on_disconnect()
            self.assertNotIn(1, self.squad._listeners)
            self.assertNotIn("在线", self.notes.call_args.args[1])
            await client.on_resumed()
            self.assertIn(1, self.squad._listeners)
            self.assertIn("在线", self.notes.call_args.args[1])
        with patch.object(discord.Client, "start", start):
            await self.squad._serve(1, "offline", True, False)
