"""Pause either classifier or generator while the next Discord event arrives."""

import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import settings
import test_conversation_flow


class StaleReplies(unittest.IsolatedAsyncioTestCase):
    # Reuse the six-client simulator without inheriting its separate test cases.
    deliver = test_conversation_flow.ConversationFlow.deliver

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(home)))
        test_conversation_flow.ConversationFlow.setUp(self)
        self.addAsyncCleanup(self.squad._auto.close)

    async def pending(self, *, classify=False):
        self.assertIn("Answer from Koko", await self.deliver("Koko, how do we run a reading group?"))
        started = asyncio.Event()
        self.release = asyncio.Event()

        async def delayed(*args, **kwargs):
            started.set()
            try:
                await self.release.wait()
            except asyncio.CancelledError:
                pass  # A remote service may still return the old result.
            return '{"reply":true}' if classify else "STALE_ANSWER"

        (self.judge if classify else self.chat[0]).side_effect = delayed
        self.old = asyncio.create_task(self.deliver("How many people should be in each group?"))
        self.addAsyncCleanup(self.finish)
        await asyncio.wait_for(started.wait(), timeout=2)

    async def finish(self):
        self.release.set()
        return await asyncio.wait_for(self.old, timeout=2)

    async def assert_discarded(self):
        self.assertIsNone(await self.finish(), "Sent a reply to a superseded question")
        self.assertNotIn("STALE_ANSWER", str(self.squad._voices[0].history),
                         "A reply that never reached Discord was kept as conversation history")

    async def test_another_speaker_during_generation(self):
        await self.pending()
        await self.deliver("Anyone around for dinner?", user=88)
        await self.assert_discarded()

    async def test_switch_to_another_bot_during_generation(self):
        await self.pending()
        self.assertIn("Answer from Mimi", await self.deliver("Mimi, pick a paper."))
        await self.assert_discarded()
        self.assertEqual(self.squad.follow.active(22, 11, 2), 2)

    async def test_switch_away_and_back_does_not_revive_old_answer(self):
        await self.pending()
        await self.deliver("Mimi, pick a paper.")
        self.chat[0].side_effect = None
        await self.deliver("Koko, can we meet on Friday?")
        await self.assert_discarded()

    async def test_stop_during_generation(self):
        await self.pending()
        await self.deliver("Stop!", delay=0)
        await self.assert_discarded()

    async def test_source_edited_or_deleted_during_generation(self):
        await self.pending()
        # The original version forwarded raw edits and deletes only to the timer.
        cancel = getattr(self.squad, "_cancel_message", self.squad._auto.cancel)
        cancel(22, self.mid)
        await self.assert_discarded()

    async def test_edit_of_unrelated_message_keeps_current_reply(self):
        await self.pending()
        cancel = getattr(self.squad, "_cancel_message", self.squad._auto.cancel)
        cancel(22, self.mid - 1)
        cancel(33, self.mid)
        self.assertIn("STALE_ANSWER", await self.finish())

    async def test_short_followup_supersedes_pending_classification(self):
        await self.pending(classify=True)
        reply = await asyncio.wait_for(self.deliver("u agree?", delay=0), timeout=2)
        await self.assert_discarded()
        self.assertIn("Answer from Koko", reply or "")
        self.assertEqual(self.chat[0].await_count, 2)
        self.assertIn("u agree?", self.chat[0].await_args.args[0][-1]["content"])
        self.judge.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
