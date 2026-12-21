"""Offline end-to-end coverage for message routing, classification, and memory."""

import asyncio
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

import brain
import cast
import followup
import service
import settings


class ConversationFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tick = 0
        self.mid = 0
        clock = lambda: self.tick
        # Patch only the router clock. The asyncio event loop keeps its own time.
        self.enterContext(patch.object(service, "time", NS(monotonic=clock)))
        self.squad = service.Squad(Mock())
        self.squad.follow = followup.FollowUps(clock=clock)
        self.squad._dedicated = set(range(len(cast.NAMES)))
        self.squad._has_key = True
        self.judge = AsyncMock(return_value='{"reply":true}')
        self.squad._model = NS(complete=self.judge)
        self.chat = [AsyncMock(return_value=f"Answer from {name}") for name in cast.EN]
        self.squad._voices = [
            brain.Conversation(model, clock=clock, voice=i)
            for i, model in enumerate(self.chat)
        ]

    async def deliver(self, text, *, user=11, cid=22, dm=None, mentions=(),
                      names=True, delay=6, reference=None):
        self.tick += delay
        self.mid += 1
        channel = NS(id=cid)
        if dm is not None:
            channel = Mock(spec=discord.DMChannel)
            channel.id = cid
        message = NS(id=self.mid, author=NS(id=user, bot=False), webhook_id=None,
                     guild=NS(id=settings.GUILD_ID) if dm is None else None,
                     content=text, channel=channel, mentions=[NS(id=i) for i in mentions],
                     reply=AsyncMock(), reference=reference)
        # Each connected bot receives the same guild event, but only one gets a DM.
        bots = sorted(self.squad._dedicated) if dm is None else [dm]
        for i in bots:
            await self.squad._handle(i, settings.APP_IDS[i], names, message)
        if message.reply.await_count:
            message.reply.assert_awaited_once()
            return message.reply.await_args.args[0]
        return None

    async def test_calling_only_a_name_preserves_language(self):
        for text, mentions, expected in (("mimi", (), "Hey!"), ("墨墨！", (), "你好呀！"),
                                         (f"<@{settings.APP_IDS[2]}>", (settings.APP_IDS[2],), "Hey!")):
            self.assertEqual("Answer from Mimi", await self.deliver(text, mentions=mentions))
            self.assertEqual(self.chat[2].await_args.args[0][-1]["content"], expected)

    async def test_kv_followup_returns_to_zeno_without_name_or_classifier(self):
        intro = "A KV cache keeps keys and values for earlier tokens. That avoids recomputing past attention projections during decoding."
        reason = "Only the current query needs past keys and values. Earlier queries are finished."
        self.judge.side_effect = TimeoutError()
        self.chat[3].side_effect = [intro,reason]
        self.assertEqual(await self.deliver("Zeno what is the kv cache for"),intro)
        self.assertEqual(await self.deliver("y not call it a qkv cache"),reason)
        self.judge.assert_not_awaited()
        self.assertEqual([m.await_count for m in self.chat],[0,0,0,2,0,0])
        request = self.chat[3].await_args.args[0]
        self.assertEqual([m["content"] for m in request[-3:]],
                         ["what is the kv cache for",intro,"y not call it a qkv cache"])
        self.assertIsNone(await self.deliver("y not call it a qkv cache",delay=181))

    async def test_exact_trailing_name_takes_over_and_owns_followups(self):
        await self.deliver("Zeno, hello")
        self.assertEqual(await self.deliver("which ai tool would you try first yuki"),"Answer from Yuki")
        self.assertEqual(self.chat[5].await_args.args[0][-1]["content"],"which ai tool would you try first")
        self.assertEqual(await self.deliver("why?"),"Answer from Yuki")
        self.judge.assert_not_awaited()
        self.assertEqual([m.await_count for m in self.chat],[0,0,0,1,0,2])

    async def test_name_followup_renews_then_expires(self):
        self.assertIsNone(await self.deliver("我们来组队吧"))
        first = await self.deliver("Koko, 读书会怎么分组？")
        self.assertEqual(first, "Answer from Koko")
        self.judge.assert_not_awaited()
        second = await self.deliver("那每组几人？", delay=170)
        self.assertEqual(second, "Answer from Koko")
        self.judge.assert_awaited_once()
        payload = json.loads(self.judge.await_args.args[0][-1]["content"])
        self.assertEqual(payload["user"], "读书会怎么分组？")
        self.assertEqual(payload["candidate"], "那每组几人？")
        self.assertEqual(payload["assistant"], "Answer from Koko")
        self.assertEqual(await self.deliver("每组都要有主持人吗？", delay=170),
                         "Answer from Koko")
        self.assertIsNone(await self.deliver("主持人做什么？", delay=180))
        self.assertEqual(self.judge.await_count, 2)
        self.assertEqual(sum(m.await_count for m in self.chat), 3)

    async def test_mention_semantic_rejection_closes_route(self):
        uid = settings.APP_IDS[1]
        first = await self.deliver(f"<@{uid}> Help me pick a model", mentions=[uid])
        self.assertEqual(first, "Answer from Rika")
        self.judge.return_value = '{"reply":false}'
        self.assertIsNone(await self.deliver("Who wants pizza tonight?"))
        self.assertIsNone(await self.deliver("When should we eat?"))
        self.judge.assert_awaited_once()
        self.chat[1].assert_awaited_once()

    async def test_switching_characters_keeps_just_their_answers(self):
        for i, name in enumerate(cast.EN):
            with self.subTest(name=name):
                self.chat[i].return_value = "DeepSeek is one option.\nTry a small example first."
                sent = await self.deliver(f"{name}, which model should I try?")
                self.assertEqual(sent, self.chat[i].return_value)

    async def test_unrelated_channels_and_other_people(self):
        await self.deliver("墨墨，怎么设计海报？")
        self.assertIsNone(await self.deliver("那配色呢？", cid=33))
        self.assertEqual(await self.deliver("那配色呢？"), "Answer from Mimi")
        self.assertIsNone(await self.deliver("那字体呢？", user=44))
        self.assertIsNone(await self.deliver("那字体呢？"))
        self.judge.assert_awaited_once()
        await self.deliver("Mimi, What are we talking about?", user=44)
        self.assertEqual(len(self.chat[2].await_args.args[0]), 2)

    async def test_stop_or_addressing_someone_else_never_calls_model(self):
        for stop, extra in [
            ("先不聊了", {}), ("先不聊了。", {}), ("Stop!", {}),
            ("<@99> 你的看法呢？", {"mentions": [99]}),
            ("还有别的例子吗？", {"reference": NS(resolved=NS(author=NS(id=99)))}),
        ]:
            with self.subTest(stop=stop):
                await self.deliver("Zeno，如何读论文？")
                self.assertIsNone(await self.deliver(stop, **extra))
                self.assertIsNone(await self.deliver("再讲讲？"))
        self.judge.assert_not_awaited()
        self.assertEqual(self.chat[3].await_count, 5)

    async def test_switch_voice_without_leaking_previous_context(self):
        await self.deliver("Yuki, test the prototype")
        self.assertIn("Answer from Niko", await self.deliver("Niko, let's brainstorm"))
        self.judge.assert_not_awaited()
        self.assertEqual(await self.deliver("Any more ideas?"), "Answer from Niko")
        self.assertNotIn("prototype", str(self.judge.await_args))
        self.assertNotIn("prototype", str(self.chat[4].await_args))
        self.chat[5].assert_awaited_once()

    async def test_dm_skips_classification_and_has_separate_history(self):
        await self.deliver("Rika, public question")
        for text in ("private question", "And one more"):
            self.assertEqual(await self.deliver(text, dm=1, names=False), "Answer from Rika")
        self.judge.assert_not_awaited()
        self.assertNotIn("public question", str(self.chat[1].await_args))
        self.assertIn("private question", str(self.chat[1].await_args))
        self.assertEqual(await self.deliver("Could you clarify that?"), "Answer from Rika")
        self.assertNotIn("private question", str(self.judge.await_args))
        self.assertNotIn("private question", str(self.chat[1].await_args))

    async def test_forget_clears_dm_and_guild_memory_during_cooldown(self):
        await self.deliver("One detail", dm=0)
        await self.deliver("Mimi, remember this")
        await self.deliver("清空", delay=0)
        self.assertFalse(any(voice.history for voice in self.squad._voices))
        self.assertIsNone(await self.deliver("What did I say?"))
        self.judge.assert_not_awaited()

    async def test_speaker_changes_while_classifying(self):
        started, release = asyncio.Event(), asyncio.Event()

        async def delayed(*args, **kwargs):
            started.set()
            await release.wait()
            return '{"reply":true}'

        self.judge.side_effect = delayed
        await self.deliver("Koko, what should I build?")
        task = asyncio.create_task(self.deliver("What about a game?"))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            self.assertIsNone(await self.deliver("Is anyone around?", user=55))
        finally:
            release.set()
            result = await task
        self.assertIsNone(result)
        self.chat[0].assert_awaited_once()

    async def test_stale_rejection_cannot_cancel_a_new_voice(self):
        started, release = asyncio.Event(), asyncio.Event()

        async def delayed_rejection(*args, **kwargs):
            started.set()
            await release.wait()
            return '{"reply":false}'

        self.judge.side_effect = delayed_rejection
        await self.deliver("Koko, what should I build?")
        task = asyncio.create_task(self.deliver("Anyone here?"))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            self.assertIn("Answer from Mimi", await self.deliver("Mimi, pick a paper"))
        finally:
            release.set()
            result = await task
        self.assertIsNone(result)
        self.judge.side_effect = None
        self.assertEqual(await self.deliver("How do I start reading it?"), "Answer from Mimi")
        self.chat[0].assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
