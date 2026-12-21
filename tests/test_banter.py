"""Jokes should continue a conversation while genuine handoffs end it."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

import followup
import settings
import test_conversation_flow


class Banter(unittest.IsolatedAsyncioTestCase):
    deliver = test_conversation_flow.ConversationFlow.deliver

    def setUp(self):
        home = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(home)))
        test_conversation_flow.ConversationFlow.setUp(self)
        self.addAsyncCleanup(self.squad._auto.close)
        self.judge.return_value = '{"reply":false}'

    async def test_grok_check_stays_with_mimi(self):
        self.chat[2].return_value = "Apple because it floats."
        await self.deliver("Mimi, banana or apple?")
        self.chat[2].return_value = "The apple floats, the research is ongoing."
        result = await self.deliver("Grok, is this true?")
        self.assertEqual(result, self.chat[2].return_value)
        self.assertEqual(sum(m.await_count for m in self.chat), 2)
        self.assertIn("Apple because it floats.", str(self.chat[2].await_args))
        self.assertIn("joke", self.chat[2].await_args.args[0][0]["content"].lower())
        self.judge.assert_not_awaited()

    async def test_banter_still_requires_an_active_turn(self):
        self.assertIsNone(await self.deliver("Grok, is this true?"))
        await self.deliver("Mimi, banana or apple?")
        self.assertIsNone(await self.deliver("<@900> is that true?", mentions=[900]))
        self.assertIsNone(await self.deliver("Grok, is this true?"))
        self.chat[2].assert_awaited_once()

    async def test_meme_variations_and_quiet_acknowledgement(self):
        judge = AsyncMock(return_value='{"reply":false}')
        turns = [{"role":"user","content":"banana or apple?"},{"role":"assistant","content":"Apple."}]
        for text in ("Grok is this true?", "eGrok, is this true?", "chat, is this real?", "Grok，真的假的？", "lmao", "哈哈哈哈"):
            self.assertTrue(await followup.should_reply(judge,turns,text),text)
        self.assertFalse(await followup.should_reply(judge,turns,"ok"))
        self.assertFalse(await followup.should_reply(judge,turns,"<@888> Grok, is this true?"))
        judge.assert_not_awaited()

    async def test_classifier_checks_for_a_clear_exit(self):
        await self.deliver("Mimi, banana or apple?")
        await self.deliver("bro's doing fruit science")
        instruction = self.judge.await_args.args[0][0]["content"]
        self.assertIn('Default to {"reply":true}', instruction)
        self.assertIn('clear', instruction)
