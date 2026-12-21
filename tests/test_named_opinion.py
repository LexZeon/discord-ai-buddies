"""Opinion routing and the identity of the responding account."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cast
import settings
import test_conversation_flow


MIMI = cast.EN.index("Mimi")
ZENO = cast.EN.index("Zeno")
TALK = "Shared benchmarks help small labs."
QUESTION = "Give a short speech about open science."


class NamedOpinion(unittest.IsolatedAsyncioTestCase):
    deliver = test_conversation_flow.ConversationFlow.deliver

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(tmp)))
        test_conversation_flow.ConversationFlow.setUp(self)
        self.addAsyncCleanup(self.squad._auto.close)
        self.chat[MIMI].return_value = TALK
        self.chat[ZENO].return_value = "My view as Zeno."
        self.senders = []
        handle = self.squad._handle

        async def track_account(index, bot_id, names, message):
            before = message.reply.await_count
            await handle(index, bot_id, names, message)
            if message.reply.await_count > before:
                self.senders.append(cast.EN[settings.APP_IDS.index(bot_id)])

        self.squad._handle = track_account

    def assert_mimi_quoted(self):
        messages = self.chat[ZENO].await_args.args[0]
        context = [m["content"] for m in messages[1:-1]]
        self.assertIn(TALK, str(context))
        self.assertIn("Mimi", str(context))
        self.assertIn(QUESTION, str(context))
        self.assertNotIn(TALK, messages[0]["content"])
        self.assertNotIn(TALK, str(self.squad._voices[ZENO].history))

    async def test_12_require_explicit_zeno_after_seven_minutes(self):
        await self.deliver("Mimi, " + QUESTION)
        self.assertIsNone(await self.deliver("u agree?", delay=420))
        self.assertEqual(self.senders, ["Mimi"])
        self.chat[ZENO].assert_not_awaited()
        await self.deliver("Zeno u agree?")
        self.assertEqual(self.senders, ["Mimi", "Zeno"])
        self.assertEqual(self.chat[ZENO].await_args.args[0][-1]["content"], "u agree?")
        self.assert_mimi_quoted()

    async def test_12_bare_name_does_not_extend_old_topic(self):
        await self.deliver("Mimi, " + QUESTION)
        await self.deliver("Zeno", delay=420)
        await self.deliver("u agree?")
        self.assertEqual(self.senders, ["Mimi", "Zeno", "Zeno"])
        self.assertNotIn(TALK, str(self.chat[ZENO].await_args_list))

    async def test_12_no_crossing_privacy_boundaries(self):
        for cid, kind in enumerate(("expired", "interruption", "stop", "forget",
                                    "other channel", "other user", "DM"), start=100):
            with self.subTest(kind=kind):
                await self.deliver("Mimi, " + QUESTION, cid=cid)
                if kind == "interruption":
                    await self.deliver("hello there", user=33, cid=cid)
                elif kind == "stop":
                    await self.deliver("stop", cid=cid)
                elif kind == "forget":
                    await self.deliver("Koko forget", cid=cid)
                await self.deliver("Zeno u agree?", user=44 if kind == "other user" else 11,
                                   cid=cid + 100 if kind == "other channel" else cid,
                                   dm=ZENO if kind == "DM" else None,
                                   delay=1801 if kind == "expired" else 420)
                self.assertEqual(self.senders[-1], "Zeno")
                self.assertNotIn(TALK, str(self.chat[ZENO].await_args))

    async def test_13_retrieve_latest_named_mimi_instead_of_zenos_last_reply(self):
        self.chat[MIMI].return_value = "The earlier talk about parrots."
        await self.deliver("Mimi, give a talk about birds.")
        self.chat[MIMI].return_value = TALK
        await self.deliver("Mimi, " + QUESTION)
        await self.deliver("Zeno, how are you?", delay=420)
        self.assertNotIn(TALK, str(self.chat[ZENO].await_args))
        await self.deliver("Agree with mini?")
        self.assertEqual(self.senders, ["Mimi", "Mimi", "Zeno", "Zeno"])
        self.assertNotIn("parrots", str(self.chat[ZENO].await_args))
        self.assert_mimi_quoted()

    async def test_13_correcting_a_name_keeps_zeno_as_speaker(self):
        await self.deliver("Mimi, " + QUESTION)
        await self.deliver("Zeno u agree?", delay=420)
        await self.deliver("Agree with mini?")
        await self.deliver("Mimi I mean")
        self.assertEqual(self.senders, ["Mimi", "Zeno", "Zeno", "Zeno"])
        self.chat[MIMI].assert_awaited_once()
        self.assert_mimi_quoted()

    async def test_13_mini_is_not_a_standalone_wake_word(self):
        for text in ("mini", "Mini, hello", "mini PC or laptop?", "Agree with mini?"):
            self.assertIsNone(await self.deliver(text), text)
        self.assertEqual(self.senders, [])


if __name__ == "__main__":
    unittest.main()
