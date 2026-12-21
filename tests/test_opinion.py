"""Check follow-up routing across public characters, without Discord or DeepSeek."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS

import settings
import test_conversation_flow


class PublicOpinion(unittest.IsolatedAsyncioTestCase):
    deliver = test_conversation_flow.ConversationFlow.deliver

    def setUp(self):
        h = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(h)))
        test_conversation_flow.ConversationFlow.setUp(self)
        self.addAsyncCleanup(self.squad._auto.close)
        self.chat[3].return_value = "Apple. It wins."
        self.chat[2].return_value = "Hi!"

    async def test_short_opinion_even_when_classifier_would_reject(self):
        self.judge.return_value = '{"reply":false}'
        await self.deliver("mimi")
        self.assertEqual(await self.deliver("u agree?"), "Hi!")
        self.judge.assert_not_awaited()

    async def test_question_right_after_a_fast_greeting(self):
        await self.deliver("mimi")
        async def advance(delay):
            self.tick += delay
        with patch.object(test_conversation_flow.service,"asyncio",NS(sleep=advance)):
            self.assertEqual(await self.deliver("u agree?",delay=0.3), "Hi!")

    async def test_use_just_the_relevant_turn_for_an_explicit_question(self):
        await self.deliver("Zeno, older unrelated topic")
        await self.deliver("Zeno, banana or apple?")
        await self.deliver("Mimi")
        self.assertNotIn("banana", str(self.chat[2].await_args))
        self.assertEqual(await self.deliver("u agree?"), "Hi!")
        msgs = self.chat[2].await_args.args[0]
        self.assertIn("banana or apple?", str(msgs))
        self.assertIn("Apple. It wins.", str(msgs))
        self.assertNotIn("older unrelated", str(msgs))
        self.assertNotIn("Apple. It wins.", str(self.squad._voices[2].history))
        self.assertNotIn("banana", msgs[0]["content"])
        self.assertEqual(msgs[-1]["content"], "u agree?")

    async def test_isolation(self):
        for kind in ["other user", "stop", "forget", "timeout", "other channel", "DM", "different question", "edit"]:
            with self.subTest(kind=kind):
                await self.deliver("Zeno, banana or apple?")
                if kind == "other user":
                    await self.deliver("hello there", user=33)
                elif kind == "stop":
                    await self.deliver("stop")
                elif kind == "forget":
                    await self.deliver("Koko forget")
                elif kind == "edit":
                    getattr(self.squad, "_cancel_message", self.squad._auto.cancel)(22, self.mid)
                args = {"cid":77} if kind == "other channel" else {"dm":2} if kind=="DM" else {}
                await self.deliver("mimi", delay=185 if kind=="timeout" else 5, **args)
                await self.deliver("Why?" if kind=="different question" else "u agree?", **args)
                self.assertNotIn("banana", str(self.chat[2].await_args))
                self.assertNotIn("Apple. It wins.", str(self.chat[2].await_args))

    async def test_current_channel_only_for_sensitive_content(self):
        self.chat[3].return_value = "https://example.org/private"
        await self.deliver("Zeno, banana or apple?")
        await self.deliver("mimi")
        await self.deliver("u agree?")
        self.assertNotIn("banana", str(self.chat[2].await_args))
        self.assertNotIn("example.org", str(self.chat[2].await_args))
